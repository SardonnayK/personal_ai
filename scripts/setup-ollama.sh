#!/usr/bin/env bash
# Phase 1: verify Ollama health + GPU, pull missing models, run smoke tests.
# Idempotent: safe to re-run. Config comes from .env (see .env.example).
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

require_cmd docker
require_cmd curl
load_env

CHAT_MODEL="${OLLAMA_CHAT_MODEL:-hermes3:8b}"
EMBED_MODEL="${OLLAMA_EMBED_MODEL:-nomic-embed-text}"
HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
API="http://${HOST}:${OLLAMA_PORT:-11434}"

ollama_exec() { dc exec -T ollama "$@"; }

# 1. Vault
require_vault
log "Vault OK: $VAULT_PATH"
ollama_exec test -d /vault || die "/vault is not mounted in the ollama container. Recreate it: docker compose up -d --force-recreate ollama"

# 2. Container health
log "Waiting for ollama to be healthy..."
wait_healthy ollama "${OLLAMA_WAIT_TIMEOUT:-120}"
log "Container healthy."

# 3. GPU visibility inside the container
if gpu="$(ollama_exec nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>&1)"; then
  log "GPU visible in container: $gpu"
else
  die "nvidia-smi failed inside the ollama container: $gpu
Check the NVIDIA driver and container toolkit (Linux) or Docker Desktop WSL2 GPU support (Windows), then: docker compose up -d --force-recreate ollama"
fi

# 4. Pull models only if missing (bare names resolve to :latest)
have_model() {
  local want="$1" have
  case "$want" in *:*) ;; *) want="$want:latest" ;; esac
  have="$(ollama_exec ollama list | awk 'NR>1 {print $1}')"
  printf '%s\n' "$have" | grep -Fxq "$want"
}
for m in "$CHAT_MODEL" "$EMBED_MODEL"; do
  if have_model "$m"; then
    log "Model present: $m"
  else
    log "Pulling model: $m (this can take a while)"
    ollama_exec ollama pull "$m" || die "Failed to pull '$m'. Check the model name and internet access."
  fi
done

# 5. Smoke tests via the published API
log "Smoke test: generation with $CHAT_MODEL"
gen="$(curl -sS --max-time 300 "$API/api/generate" \
  -d "{\"model\":\"$CHAT_MODEL\",\"prompt\":\"Reply with the single word: ready\",\"stream\":false,\"options\":{\"num_predict\":16}}")" \
  || die "Generation request to $API failed. Is the port published? Check: docker compose ps"
case "$gen" in *'"error"'*) die "Generation failed: $gen" ;; esac
resp="$(printf '%s' "$gen" | sed -n 's/.*"response":"\([^"]*\)".*/\1/p')"
[ -n "$resp" ] || die "Generation returned no text: $gen"
log "Generation response: $resp"

log "Smoke test: embedding with $EMBED_MODEL"
emb="$(curl -sS --max-time 120 "$API/api/embed" \
  -d "{\"model\":\"$EMBED_MODEL\",\"input\":\"hello vault\"}")" \
  || die "Embedding request to $API failed."
case "$emb" in *'"error"'*) die "Embedding failed: $emb" ;; esac
printf '%s' "$emb" | grep -q '"embeddings":\[\[' || die "Embedding returned no vector: ${emb:0:200}"
dims="$(printf '%s' "$emb" | sed -n 's/.*"embeddings":\[\[\([^]]*\)\]\].*/\1/p' | awk -F, '{print NF}')"
log "Embedding OK: $dims dimensions"

# 6. Confirm the chat model actually runs on the GPU (loaded by the test above)
ps_line="$(ollama_exec ollama ps | awk -v m="$CHAT_MODEL" 'NR>1 && index($1,m)==1')"
log "Loaded: ${ps_line:-<chat model not listed by 'ollama ps'>}"
case "$ps_line" in
  *GPU*) ;;
  *) die "Chat model is not reported on GPU by 'ollama ps' (CPU fallback would be very slow). Inspect: docker compose logs ollama" ;;
esac

log "Ollama setup complete."
