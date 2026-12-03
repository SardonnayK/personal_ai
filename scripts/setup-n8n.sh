#!/usr/bin/env bash
# Prepare and verify n8n: secrets, owner, credentials, workflows, chat page. Idempotent.
# Config comes from .env (see .env.example). Run ./scripts/setup-vault-svc.sh first (the n8n
# workflows call vault-svc); ./scripts/setup.sh runs everything in order.
# What it does:
#   1. generate secrets into .env (only if absent);
#   2. start n8n + its proxy edge (n8n has no vault mount and no internet access);
#   3. create the owner via REST if missing;
#   4. import the credentials (tokens never touch the repo: built here from .env);
#   5. render __LOCAL_MODEL__ into the workflows, import and publish n8n/workflows/*.json
#      (n8n/templates/ is never imported);
#   6. remove leftovers of the local-model spike from n8n;
#   7. check that the webhooks and the chat page are live and protected.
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
MODEL="${LOCAL_MODEL:-qwen3:8b}"
[[ "$MODEL" =~ ^[A-Za-z0-9._:/-]+$ ]] || die "LOCAL_MODEL '$MODEL' has unexpected characters."
CHAT_PATH="orchestrator-chat"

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
for t in N8N_CAPTURE_TOKEN ORCH_TOKEN JOB_TOKEN VAULT_SVC_TOKEN_N8N VAULT_SVC_TOKEN_VOICE VAULT_SVC_TOKEN_CONSOLIDATE; do
  if set_env_if_empty "$t" "$(openssl rand -hex 24)"; then log "Generated $t."; fi
done
set_env_if_empty N8N_OWNER_EMAIL "owner@personal-ai.local" && log "Set N8N_OWNER_EMAIL." || true
if set_env_if_empty N8N_OWNER_PASSWORD "Aa1-$(openssl rand -hex 12)"; then log "Generated N8N_OWNER_PASSWORD (see .env)."; fi

# 2. Start (no-op if running; recreates on config change) and wait for health
log "Starting n8n and its proxy edge..."
dc --profile automation up -d n8n n8n-proxy >/dev/null \
  || die "docker compose could not start n8n. Inspect: docker compose logs n8n vault-svc"
log "Waiting for n8n to be healthy..."
wait_healthy n8n "${N8N_WAIT_TIMEOUT:-180}"
log "n8n healthy."
n8n_cli() { dc exec -T n8n n8n "$@"; }

# 3. Owner (CLI import needs an owner). REST first-run setup; no UI step required.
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

# 4. Credentials (fixed ids => re-import updates in place, no duplicates).
# Built at runtime so tokens never land in the repo; piped via stdin into the container's /tmp.
# The workflows reference these ids/names; keep them in step with n8n/workflows/*.json.
printf '[
{"id":"capturetoken0001","name":"Capture token","type":"httpHeaderAuth","data":{"name":"X-Capture-Token","value":"%s"}},
{"id":"orchtoken000001","name":"Orch token","type":"httpHeaderAuth","data":{"name":"X-Orch-Token","value":"%s"}},
{"id":"jobtoken00000001","name":"Job token","type":"httpHeaderAuth","data":{"name":"X-Job-Token","value":"%s"}},
{"id":"vaultsvctoken001","name":"vault-svc token","type":"httpHeaderAuth","data":{"name":"Authorization","value":"Bearer %s"}},
{"id":"ollamalocal00001","name":"Ollama local","type":"ollamaApi","data":{"baseUrl":"http://ollama:11434"}}
]' "$N8N_CAPTURE_TOKEN" "$ORCH_TOKEN" "$JOB_TOKEN" "$VAULT_SVC_TOKEN_N8N" \
  | dc exec -T n8n sh -c 'cat > /tmp/cred.json'
n8n_cli import:credentials --input=/tmp/cred.json >/dev/null \
  || { dc exec -T n8n rm -f /tmp/cred.json; die "Credential import failed. See: docker compose logs n8n"; }
dc exec -T n8n rm -f /tmp/cred.json
log "Credentials imported (5)."

# 5. Workflows. Each JSON has a fixed top-level "id", so import upserts (no duplicates).
# __LOCAL_MODEL__ is rendered into a copy; the repo files are never changed.
shopt -s nullglob
files=("$REPO_ROOT"/n8n/workflows/*.json)
[ "${#files[@]}" -gt 0 ] || die "No workflows in n8n/workflows/*.json"
dc exec -T n8n sh -c 'rm -rf /tmp/wf && mkdir /tmp/wf'
ids=()
for f in "${files[@]}"; do
  id="$(sed -n 's/^  "id": *"\([^"]*\)",\{0,1\}$/\1/p' "$f" | head -n1)"
  [ -n "$id" ] || die "$f has no top-level \"id\" at two-space indent (needed for idempotent import)."
  ids+=("$id")
  sed "s|__LOCAL_MODEL__|$MODEL|g" "$f" | dc exec -T n8n sh -c "cat > /tmp/wf/$(basename "$f")"
done
n8n_cli import:workflow --separate --input=/tmp/wf/ >/dev/null \
  || { dc exec -T n8n rm -rf /tmp/wf; die "Workflow import failed. See: docker compose logs n8n"; }
dc exec -T n8n rm -rf /tmp/wf
log "Imported ${#files[@]} workflow file(s) (model: $MODEL)."

# Publish every time: a re-import only updates the draft. n8n needs a restart to register webhooks.
for id in "${ids[@]}"; do
  n8n_cli publish:workflow --id="$id" >/dev/null || die "Publishing workflow $id failed."
  log "Published workflow $id."
done

# 6. Spike leftovers (the WP0a harness and its credential) must not stay in a running n8n.
# A fresh n8n_data volume never has them. The REST API is used because the CLI cannot delete.
jar="$(mktemp)"; trap 'rm -f "$jar"' EXIT
rest() { # rest <METHOD> <path>: authenticated call to the n8n editor API
  if [ "$1" = POST ]; then
    curl -fsS --max-time 20 -b "$jar" -o /dev/null -X POST "$BASE/rest/$2" -H 'Content-Type: application/json' -d '{}'
  else
    curl -fsS --max-time 20 -b "$jar" -o /dev/null -X "$1" "$BASE/rest/$2"
  fi
}
if curl -fsS --max-time 20 -c "$jar" -o /dev/null -X POST "$BASE/rest/login" -H 'Content-Type: application/json' \
     -d "$(printf '{"emailOrLdapLoginId":"%s","password":"%s"}' "$N8N_OWNER_EMAIL" "$N8N_OWNER_PASSWORD")"; then
  for id in spikeharness0001 spikestub000001; do
    if n8n_cli list:workflow 2>/dev/null | tr -d '\r' | grep -q "^$id|"; then
      rest POST "workflows/$id/deactivate" || true
      rest POST "workflows/$id/archive" || true
      rest DELETE "workflows/$id" || true
      log "Removed spike workflow $id."
    fi
  done
  rest DELETE credentials/spikeollama0001 2>/dev/null || true
  rest DELETE credentials/chatbasicauth001 2>/dev/null || true   # the chat page used basic auth before n8n user auth
else
  warn "Could not log in to n8n to remove spike leftovers (skipped; harmless on a fresh install)."
fi

log "Restarting n8n to register the published workflows..."
dc restart n8n >/dev/null
wait_healthy n8n "${N8N_WAIT_TIMEOUT:-180}"

# 7. The chat page and the webhooks must be live and protected.
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@" 2>/dev/null || true; }
# Chat page: n8n user auth. Without a session cookie the page must not run the agent; with one it is
# let through. The probe sends an EMPTY message: past auth, "Normalise" rejects it before any model call.
chat="$BASE/webhook/$CHAT_PATH/chat"
chat_post() { code "$@" -X POST "$chat" -H 'Content-Type: application/json' \
  -d '{"action":"sendMessage","sessionId":"setup-check","chatInput":""}'; }
login_body="$(printf '{"emailOrLdapLoginId":"%s","password":"%s"}' "$N8N_OWNER_EMAIL" "$N8N_OWNER_PASSWORD")"
waited=0
# /healthz is green before the editor API is back after the restart: retry the login.
until curl -fsS --max-time 20 -c "$jar" -o /dev/null -X POST "$BASE/rest/login" -H 'Content-Type: application/json' -d "$login_body" 2>/dev/null; do
  [ "$waited" -lt 90 ] || die "Cannot log in to n8n as $N8N_OWNER_EMAIL to check the chat page. Check N8N_OWNER_PASSWORD in .env and: docker compose logs n8n"
  sleep 3; waited=$((waited + 3))
done
waited=0
until [ "$(chat_post)" = "401" ]; do
  [ "$waited" -lt 90 ] || die "Chat page $chat did not answer 401 without a session after 90s. Is the workflow published? Check: docker compose logs n8n"
  sleep 3; waited=$((waited + 3))
done
c="$(chat_post -b "$jar")"
{ [ "$c" != "401" ] && [ "$c" != "403" ] && [ "$c" != "000" ]; } \
  || die "Chat page refused a logged-in session (HTTP $c). Expected it to pass n8n user auth."
c="$(code "$chat")"
[ "$c" != "200" ] || die "Chat page served its page without a session (expected a redirect to n8n sign-in)."
for hook in orchestrator run-subagent capture-note; do
  c="$(code -X POST "$BASE/webhook/$hook" -H 'Content-Type: application/json' -d '{}')"
  [ "$c" = "403" ] || die "POST /webhook/$hook without a token returned '$c' (expected 403). Is it published?"
done
log "Chat page needs an n8n session (no session: 401, no agent run); webhooks reject calls without their token."

log "n8n setup complete."
log "UI:        $BASE   (owner: $N8N_OWNER_EMAIL, password in .env)"
log "Chat page: $BASE/webhook/$CHAT_PATH/chat   (sign in to the n8n UI in the same browser first; approve the n8n consent screen if it asks)"
log "Webhooks:  POST $BASE/webhook/{orchestrator,run-subagent,capture-note} (tokens in .env)"
log "Example:   curl -X POST $BASE/webhook/capture-note -H 'X-Capture-Token: <N8N_CAPTURE_TOKEN from .env>' -H 'Content-Type: application/json' -d '{\"title\":\"Hello\",\"body\":\"First note\"}'"
