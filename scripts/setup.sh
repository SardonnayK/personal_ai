#!/usr/bin/env bash
# One entry point: bring the whole stack to a working state. Idempotent; stops at the first failure.
# Usage: cp .env.example .env   (set VAULT_PATH)   then   ./scripts/setup.sh
# Options: --webrtc-test   also run the real WebRTC handshake check after setup.
# Order: vault scaffold, ollama (pulls LOCAL_MODEL), speaches (downloads STT/TTS models),
#        vault-svc, n8n (+ workflows, chat page), voice. Each step starts what it needs, generates
#        the secrets it owns into .env, and verifies itself. Re-run any time; nothing is overwritten.
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

voice_args=()
for a in "$@"; do
  case "$a" in
    --webrtc-test) voice_args+=(--webrtc-test) ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "Unknown argument: $a (supported: --webrtc-test)" ;;
  esac
done

require_cmd docker
dc version >/dev/null 2>&1 || die "'docker compose' is not available. Start Docker Desktop (or install the compose plugin)."
[ -f "$REPO_ROOT/.env" ] || die ".env not found. Run: cp .env.example .env  and set VAULT_PATH."

# Read BIND_ADDR from the file without exporting anything: the steps below generate secrets
# into .env, and an early load_env would leak empty values into their environment.
bind="$(grep -E '^BIND_ADDR=' "$REPO_ROOT/.env" | tail -n1 | cut -d= -f2- | tr -d '\r' || true)"
bind="${BIND_ADDR:-$bind}"
case "$bind" in
  0.0.0.0|::|'[::]') die "BIND_ADDR=$bind publishes every port on all interfaces. Use 127.0.0.1 (default) or a specific Tailscale IP, and see .env.example (VOICE_AUTH_*)." ;;
esac

here="$(dirname "${BASH_SOURCE[0]}")"
step() { # step <script> [args...]
  local s="$1"; shift
  log "=== $s"
  bash "$here/$s" "$@" || die "$s failed. Fix the error above, then re-run ./scripts/setup.sh (it is safe to re-run)."
}

step setup-vault.sh
step setup-ollama.sh
step setup-speaches.sh
step setup-vault-svc.sh
step setup-n8n.sh
step setup-voice.sh ${voice_args[@]+"${voice_args[@]}"}

chmod 600 "$REPO_ROOT/.env" 2>/dev/null || true   # secrets live here; a no-op on NTFS mounts
load_env
log "Stack is up."
log "Voice:     http://localhost:${VOICE_AGENT_PORT:-7860}/client/"
log "Chat page: http://localhost:${N8N_PORT:-5678}/webhook/orchestrator-chat/chat   (sign in to the n8n UI in the same browser first; approve the n8n consent screen if it asks)"
log "n8n UI:    http://localhost:${N8N_PORT:-5678}   (owner: N8N_OWNER_EMAIL / N8N_OWNER_PASSWORD in .env)"
log "next: run scripts/doctor.sh"
