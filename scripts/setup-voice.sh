#!/usr/bin/env bash
# Phase 2c: prepare and verify the voice agent (voice-agent + coturn + ollama + speaches).
# Idempotent: safe to re-run. Config comes from .env (see .env.example).
# Order: ./scripts/setup-voice.sh FIRST (creates the TURN password + inbox; it stops at the
#        health check if the stack is down), then
#        docker compose --profile voice up -d --build
# ...then re-run this script. Models must already be pulled (setup-ollama.sh / setup-speaches.sh).
# Options: --webrtc-test   also run a real WebRTC handshake from the host through coturn.
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

WEBRTC_TEST=0
for a in "$@"; do
  case "$a" in
    --webrtc-test) WEBRTC_TEST=1 ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "Unknown argument: $a (supported: --webrtc-test)" ;;
  esac
done

require_cmd docker
require_cmd openssl
load_env
require_vault

ENV_FILE="$REPO_ROOT/.env"
HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
PORT="${VOICE_AGENT_PORT:-7860}"
INBOX="$VAULT_PATH/AI Inbox"
UP_CMD="docker compose --profile voice up -d --build"

# 1. TURN credentials (only when absent). Hex only, so it is safe inside the JSON ICE_SERVERS.
set_env_if_empty TURN_USER voice >/dev/null || true
if set_env_if_empty TURN_PASSWORD "$(openssl rand -hex 24)"; then
  log "Generated TURN_PASSWORD and saved it to .env."
  warn "If coturn/voice-agent were already running, recreate them: $UP_CMD --force-recreate coturn voice-agent"
else
  log "TURN_PASSWORD already set; left unchanged."
fi

# 2. Inbox folder (host side; compose never creates it)
if [ -d "$INBOX" ]; then
  log "Inbox exists: $INBOX"
else
  mkdir -p "$INBOX" || die "Could not create '$INBOX'. Check permissions on VAULT_PATH."
  log "Created inbox folder: $INBOX"
fi

# 3. Health
for svc in ollama speaches coturn voice-agent; do
  if [ -z "$(dc ps -q --status running "$svc" 2>/dev/null || true)" ]; then
    die "$svc is not running. Start the stack with:  $UP_CMD"
  fi
  log "Waiting for $svc to be healthy..."
  wait_healthy "$svc" "${VOICE_WAIT_TIMEOUT:-180}"
  log "$svc healthy."
done

# 4. Reachability + models, checked from inside voice-agent (the container's own view
# and env, so this proves what the agent will actually use).
log "Checking Ollama and Speaches from inside voice-agent..."
dc exec -T voice-agent python - <<'PY' || die "voice-agent cannot use its backends (see above). Pull models: ./scripts/setup-ollama.sh and ./scripts/setup-speaches.sh"
import json, os, sys, urllib.request

def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode()

errors = []
ollama = os.environ["OLLAMA_BASE_URL"].rstrip("/")
if ollama.endswith("/v1"):
    ollama = ollama[:-3]
model = os.environ["OLLAMA_MODEL"]
try:
    print("ollama version:", json.loads(get(ollama + "/api/version"))["version"])
    names = {m["name"] for m in json.loads(get(ollama + "/api/tags"))["models"]}
    if model in names or f"{model}:latest" in names:
        print("ollama model present:", model)
    else:
        errors.append(f"Ollama model '{model}' is not pulled (have: {sorted(names)})")
except Exception as e:
    errors.append(f"Ollama unreachable at {ollama}: {e}")

speaches = os.environ["SPEACHES_BASE_URL"].rstrip("/")
root = speaches[:-3] if speaches.endswith("/v1") else speaches
try:
    get(root + "/health")
    print("speaches /health: ok")
    ids = {m["id"] for m in json.loads(get(speaches + "/models"))["data"]}
    for var in ("STT_MODEL", "TTS_MODEL"):
        if os.environ[var] in ids:
            print(f"speaches model present ({var}):", os.environ[var])
        else:
            errors.append(f"Speaches model '{os.environ[var]}' ({var}) is not downloaded (have: {sorted(ids)})")
except Exception as e:
    errors.append(f"Speaches unreachable at {root}: {e}")

for e in errors:
    print("ERROR:", e, file=sys.stderr)
sys.exit(1 if errors else 0)
PY
log "voice-agent can reach Ollama and Speaches; models present."

# 5. Optional real WebRTC handshake through coturn (host side, like the Windows browser)
if [ "$WEBRTC_TEST" = 1 ]; then
  require_cmd uv
  log "WebRTC test (relay-only, via coturn)..."
  uv run --script "$REPO_ROOT/scripts/webrtc_test.py" "http://${HOST}:${PORT}" \
    || die "WebRTC test failed. Inspect: docker compose logs coturn voice-agent"
fi

log "Voice setup complete."
log "Open in your browser:  http://localhost:${PORT}/client/"
