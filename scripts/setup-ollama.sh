#!/usr/bin/env bash
# Phase 1: verify Ollama health + GPU, pull LOCAL_MODEL if missing, run a smoke test.
# Idempotent: safe to re-run. Config comes from .env (see .env.example).
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

require_cmd docker
load_env

MODEL="${LOCAL_MODEL:-qwen3:8b}"

ollama_exec() { dc exec -T ollama "$@"; }

# 1. Start (no-op if running) and wait for health. Ollama has no vault mount.
dc up -d ollama >/dev/null || die "docker compose could not start ollama. Inspect: docker compose logs ollama"
log "Waiting for ollama to be healthy..."
wait_healthy ollama "${OLLAMA_WAIT_TIMEOUT:-120}"
log "Container healthy."

# 2. GPU visibility inside the container
if gpu="$(ollama_exec nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>&1)"; then
  log "GPU visible in container: $gpu"
else
  die "nvidia-smi failed inside the ollama container: $gpu
Check the NVIDIA driver and container toolkit (Linux) or Docker Desktop WSL2 GPU support (Windows), then: docker compose up -d --force-recreate ollama"
fi

# 3. Pull the one local model only if missing (bare names resolve to :latest)
have_model() {
  local want="$1" have
  case "$want" in *:*) ;; *) want="$want:latest" ;; esac
  have="$(ollama_exec ollama list | awk 'NR>1 {print $1}')"
  printf '%s\n' "$have" | grep -Fxq "$want"
}
if have_model "$MODEL"; then
  log "Model present: $MODEL"
else
  log "Pulling model: $MODEL (this can take a while)"
  ollama_exec ollama pull "$MODEL" || die "Failed to pull '$MODEL'. Check the model name and internet access."
fi

# 4. Smoke test through the CLI inside the container (Ollama publishes no host port). --think=false:
# qwen3 otherwise spends the budget thinking. The CLI prints spinner escapes; strip them.
log "Smoke test: generation with $MODEL"
raw="$(ollama_exec ollama run "$MODEL" --think=false --keepalive 30m "Reply with the single word: ready" </dev/null 2>&1)" \
  || die "Generation failed: ${raw: -300}. Inspect: docker compose logs ollama"
resp="$(printf '%s' "$raw" | sed -e 's/\x1b\[[0-9;?]*[A-Za-z]//g' | tr -d '\r' | LC_ALL=C sed 's/[^[:print:]]//g' | sed 's/^ *//;s/ *$//')"
[ -n "$resp" ] || die "Generation returned no text."
log "Generation response: $resp"

# 5. Confirm the model actually runs on the GPU (loaded by the test above)
ps_line="$(ollama_exec ollama ps | awk -v m="$MODEL" 'NR>1 && index($1,m)==1')"
log "Loaded: ${ps_line:-<model not listed by 'ollama ps'>}"
case "$ps_line" in
  *GPU*) ;;
  *) die "Model is not reported on GPU by 'ollama ps' (CPU fallback would be very slow). Inspect: docker compose logs ollama" ;;
esac

log "Ollama setup complete."
