#!/usr/bin/env bash
# Phase 3: prepare and verify n8n. Idempotent: safe to re-run. Config comes from .env.
# Order: ./scripts/setup-n8n.sh FIRST (creates the encryption key), then
#        docker compose --profile automation up -d
# ...then re-run this script (the first run stops after key + inbox if n8n is down).
# What it does: generate secrets into .env (only if absent), ensure the AI Inbox
# folder, wait for health, create the owner via REST if missing, import the
# credential + starter workflows via the n8n CLI, publish them, print the webhook URL.
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

require_cmd docker
require_cmd curl
require_cmd openssl
load_env
require_vault

ENV_FILE="$REPO_ROOT/.env"
HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
BASE="http://${HOST}:${N8N_PORT:-5678}"
INBOX="$VAULT_PATH/AI Inbox"
CRED_ID="capturetoken0001"
UP_CMD="docker compose --profile automation up -d"

# 1. Secrets (only when absent)
if set_env_if_empty N8N_ENCRYPTION_KEY "$(openssl rand -hex 32)"; then
  log "Generated N8N_ENCRYPTION_KEY and saved it to .env."
  warn "################################################################"
  warn " N8N_ENCRYPTION_KEY encrypts every credential stored in n8n."
  warn " If you lose or change it, those credentials are UNRECOVERABLE."
  warn " Back up .env. Never delete or regenerate this value."
  warn "################################################################"
else
  log "N8N_ENCRYPTION_KEY already set; left unchanged."
fi
if set_env_if_empty N8N_CAPTURE_TOKEN "$(openssl rand -hex 24)"; then log "Generated N8N_CAPTURE_TOKEN."; fi
set_env_if_empty N8N_OWNER_EMAIL "owner@personal-ai.local" && log "Set N8N_OWNER_EMAIL." || true
if set_env_if_empty N8N_OWNER_PASSWORD "Aa1-$(openssl rand -hex 12)"; then log "Generated N8N_OWNER_PASSWORD (see .env)."; fi

# 2. Inbox folder (host side; compose never creates it)
if [ -d "$INBOX" ]; then
  log "Inbox exists: $INBOX"
else
  mkdir -p "$INBOX" || die "Could not create '$INBOX'. Check permissions on VAULT_PATH."
  log "Created inbox folder: $INBOX"
fi
probe="$INBOX/.n8n-write-test.$$"
{ : > "$probe"; } 2>/dev/null && rm -f "$probe" \
  || die "Inbox '$INBOX' is not writable by this user. Fix its permissions."
log "Inbox is writable."

# 3. Health
if [ -z "$(dc ps -q --status running n8n 2>/dev/null || true)" ]; then
  die "n8n is not running. Start it with:  $UP_CMD
(If you started it before this script generated the key, it refused to start; run the command above now.)"
fi
log "Waiting for n8n to be healthy..."
wait_healthy n8n "${N8N_WAIT_TIMEOUT:-180}"
log "n8n healthy."
n8n_cli() { dc exec -T n8n n8n "$@"; }

# 4. Owner (CLI import needs an owner). REST first-run setup; no UI step required.
# /healthz turns green before the editor API is ready; poll until settings are served.
settings=""; waited=0
until [[ "$settings" == *showSetupOnFirstLoad* ]]; do
  settings="$(curl -sS --max-time 15 "$BASE/rest/settings" 2>/dev/null || true)"
  settings="${settings//[[:space:]]/}"
  [[ "$settings" == *showSetupOnFirstLoad* ]] && break
  [ "$waited" -lt 90 ] || die "Cannot read $BASE/rest/settings after 90s (is n8n-proxy up?). Check: docker compose --profile automation ps; docker compose logs n8n"
  sleep 3; waited=$((waited + 3))
done
if [[ "$settings" == *'"showSetupOnFirstLoad":true'* ]]; then
  log "No owner yet; creating $N8N_OWNER_EMAIL via REST."
  body="$(printf '{"email":"%s","firstName":"Owner","lastName":"Local","password":"%s"}' "$N8N_OWNER_EMAIL" "$N8N_OWNER_PASSWORD")"
  if ! curl -fsS --max-time 30 -o /dev/null -X POST "$BASE/rest/owner/setup" \
       -H 'Content-Type: application/json' -d "$body"; then
    die "Owner setup via REST failed. Do it once in the browser instead:
  1. Open $BASE
  2. Fill in the owner form (any email/password), then re-run this script.
Details: docker compose logs n8n"
  fi
  log "Owner created. UI login: $N8N_OWNER_EMAIL / (N8N_OWNER_PASSWORD in .env)"
else
  log "Owner already exists."
fi

# 5. Credential for webhook auth (fixed id => re-import updates in place, no duplicates).
# Built at runtime so the token never lands in the repo; piped via stdin into the container's /tmp.
printf '[{"id":"%s","name":"Capture token","type":"httpHeaderAuth","data":{"name":"X-Capture-Token","value":"%s"}}]' \
  "$CRED_ID" "$N8N_CAPTURE_TOKEN" \
  | dc exec -T n8n sh -c 'cat > /tmp/cred.json'
n8n_cli import:credentials --input=/tmp/cred.json >/dev/null \
  || { dc exec -T n8n rm -f /tmp/cred.json; die "Credential import failed. See: docker compose logs n8n"; }
dc exec -T n8n rm -f /tmp/cred.json
log "Webhook credential imported."

# 6. Workflows. Each JSON has a fixed "id", so import upserts (no duplicates).
shopt -s nullglob
files=("$REPO_ROOT"/n8n/workflows/*.json)
[ "${#files[@]}" -gt 0 ] || die "No workflows in n8n/workflows/*.json"
ids=()
for f in "${files[@]}"; do
  id="$(sed -n 's/^ *"id": *"\([^"]*\)",\{0,1\}$/\1/p' "$f" | head -n1)"
  [ -n "$id" ] || die "$f has no top-level \"id\" (needed for idempotent import)."
  ids+=("$id")
done
n8n_cli import:workflow --separate --input=/workflows/ >/dev/null \
  || die "Workflow import failed. See: docker compose logs n8n"
log "Imported ${#files[@]} workflow file(s)."

# Publish only what is not yet active; n8n needs a restart to register new webhooks.
active="$(n8n_cli list:workflow --active=true --onlyId 2>/dev/null | tr -d '\r' || true)"
restart=0
for id in "${ids[@]}"; do
  if printf '%s\n' "$active" | grep -qx "$id"; then
    log "Workflow $id already published."
  else
    n8n_cli publish:workflow --id="$id" >/dev/null || die "Publishing workflow $id failed."
    log "Published workflow $id."
    restart=1
  fi
done
if [ "$restart" -eq 1 ]; then
  log "Restarting n8n to register published workflows..."
  dc restart n8n >/dev/null
  wait_healthy n8n "${N8N_WAIT_TIMEOUT:-180}"
fi

log "n8n setup complete."
log "UI:       $BASE   (owner: $N8N_OWNER_EMAIL, password in .env)"
log "Webhook:  POST $BASE/webhook/capture-note"
log "Example:  curl -X POST $BASE/webhook/capture-note -H 'X-Capture-Token: <N8N_CAPTURE_TOKEN from .env>' -H 'Content-Type: application/json' -d '{\"title\":\"Hello\",\"body\":\"First note\"}'"
