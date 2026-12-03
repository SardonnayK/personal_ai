#!/usr/bin/env bash
# Prepare and verify vault-svc, the only container that mounts the vault.
# Idempotent: safe to re-run. Config comes from .env (see .env.example).
# What it does: generate the three bearer tokens into .env (only if absent), check the vault
# scaffold exists, build and start vault-svc, wait for health, then prove from inside the
# container that the definitions are valid, the vault is writable and auth works.
# Run ./scripts/setup-vault.sh first (it creates the tree and seeds the agents).
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

require_cmd docker
require_cmd openssl
load_env
require_vault

# 1. Tokens (only when absent). Hex only, so they are safe in headers, JSON and sed.
for t in VAULT_SVC_TOKEN_N8N VAULT_SVC_TOKEN_VOICE VAULT_SVC_TOKEN_CONSOLIDATE; do
  if set_env_if_empty "$t" "$(openssl rand -hex 24)"; then log "Generated $t."; else log "$t already set; left unchanged."; fi
done

# 2. Scaffold must exist (compose mounts the three zones and refuses to invent them)
for z in personal project machine; do
  [ -d "$VAULT_PATH/$z" ] || die "'$VAULT_PATH/$z' is missing. Run ./scripts/setup-vault.sh first."
done
[ -f "$VAULT_PATH/machine/agents/sol/agent.md" ] || die "The orchestrator definition is missing. Run ./scripts/setup-vault.sh first."

# 3. Build and start (re-creates the container if a token or the image changed)
log "Building and starting vault-svc..."
dc up -d --build vault-svc >/dev/null || die "docker compose could not start vault-svc. Inspect: docker compose logs vault-svc"
wait_healthy vault-svc "${VAULT_SVC_WAIT_TIMEOUT:-120}"
log "vault-svc healthy."

# 4. Checks from inside the container (its own view of the mounts and env)
log "Checking definitions, vault write access and token auth from inside vault-svc..."
dc exec -T vault-svc python - <<'PY' || die "vault-svc check failed (see above). Inspect: docker compose logs vault-svc"
import json, os, sys, urllib.error, urllib.request

base = "http://127.0.0.1:8080"
errors = []

def call(path, token=None):
    req = urllib.request.Request(base + path)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()

code, body = call("/health")
health = json.loads(body)
print("health:", body)
if code != 200 or health.get("status") != "ok":
    errors.append(f"/health is not ok (invalid_agents: {health.get('invalid_agents')}). Run: docker compose exec vault-svc python -m vault_svc validate")

if call("/agents")[0] != 401:
    errors.append("/agents answered without a token (expected 401)")
code, body = call("/agents", os.environ["VAULT_SVC_TOKEN_N8N"])
if code != 200:
    errors.append(f"/agents with the n8n token returned {code}")
else:
    print("agents:", ", ".join(a["name"] for a in json.loads(body)["agents"]))

probe = os.path.join(os.environ["VAULT_PATH"], "personal", ".vault-svc-write-test")
try:
    open(probe, "w").close()
    os.remove(probe)
    print("vault writable: yes")
except OSError as e:
    errors.append(f"vault is not writable by uid {os.getuid()} ({e}). On native Linux give that uid access, e.g. sudo chown -R 10001 \"$VAULT_PATH\" or sudo setfacl -R -m u:10001:rwX \"$VAULT_PATH\"")

for e in errors:
    print("ERROR:", e, file=sys.stderr)
sys.exit(1 if errors else 0)
PY
log "vault-svc setup complete."
