#!/usr/bin/env bash
# WP0a: local-model tool-calling spike. Runs 30 prompts per model on the n8n native path
# (webhook -> AI Agent -> Ollama node -> 6 stub tools) and on Ollama's /v1 path (as Pipecat
# sends it), then prints one markdown row per model x path.
#
#   bash scripts/spike/toolcall.sh --models hermes3:8b,qwen3:8b,qwen3:4b
#
# Options:
#   --models a,b,c     required; models must already be pulled (this script never pulls)
#   --paths n8n,v1     default both
#   --limit N          score only N prompts spread over the four kinds (smoke test)
#   --stop-speaches    stop the voice-profile Speaches container to free VRAM (else refuse)
# Env: SPIKE_OUT  output dir (default scripts/spike/results)
# Exit 0 = the matrix ran to completion (pass/fail per row is in the table, not the exit code).
# Compose: docker-compose.yml + docker-compose.spike.yml (mounts n8n/spike into n8n only).
# Never prints secrets: the n8n credential holds only the Ollama base URL.
set -euo pipefail

# shellcheck source=../lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib/common.sh"

require_cmd docker
require_cmd curl
require_cmd jq
require_cmd uv
load_env

MODELS="" PATHS_RUN="n8n,v1" LIMIT=0 STOP_SPEACHES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --models) MODELS="${2:-}"; shift 2 ;;
    --paths) PATHS_RUN="${2:-}"; shift 2 ;;
    --limit) LIMIT="${2:-0}"; shift 2 ;;
    --stop-speaches) STOP_SPEACHES=1; shift ;;
    -h|--help) sed -n '2,17p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "Unknown option: $1" ;;
  esac
done
[ -n "$MODELS" ] || die "--models is required, e.g. --models hermes3:8b,qwen3:8b,qwen3:4b"

SPIKE_DIR="$REPO_ROOT/scripts/spike"
OUT="${SPIKE_OUT:-$SPIKE_DIR/results}"
mkdir -p "$OUT"
HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
OLLAMA_URL="http://${HOST}:${OLLAMA_PORT:-11434}"
N8N_URL="http://${HOST}:${N8N_PORT:-5678}"
CRED_ID="spikeollama0001"
WF_IDS=(spikestub000001 spikeharness0001)

spike_dc() { (cd "$REPO_ROOT" && docker compose -f docker-compose.yml -f docker-compose.spike.yml --profile automation "$@"); }
n8n_cli() { spike_dc exec -T n8n n8n "$@"; }

# 1. GPU: Speaches shares the 4 GB card on a dev box
if [ -n "$(dc --profile voice ps -q --status running speaches 2>/dev/null || true)" ]; then
  if [ "$STOP_SPEACHES" -eq 1 ]; then
    log "Stopping Speaches (voice profile) to free VRAM for the spike."
    dc --profile voice stop speaches >/dev/null
  else
    die "Speaches is running and holds VRAM. Re-run with --stop-speaches (restart later: docker compose --profile voice up -d speaches)."
  fi
fi

# 2. Stack: ollama + n8n (+ proxy that publishes the webhook port)
log "Starting ollama, n8n and n8n-proxy."
spike_dc up -d ollama n8n n8n-proxy >/dev/null
wait_healthy ollama 120
wait_healthy n8n 180
log "Ensuring the n8n owner (scripts/setup-n8n.sh)."
bash "$REPO_ROOT/scripts/setup-n8n.sh" >"$OUT/setup-n8n.log" 2>&1 || { tail -20 "$OUT/setup-n8n.log"; die "setup-n8n.sh failed (see $OUT/setup-n8n.log)."; }

# 3. Models must exist
have="$(spike_dc exec -T ollama ollama list | awk 'NR>1 {print $1}')"
for m in ${MODELS//,/ }; do
  printf '%s\n' "$have" | grep -Fxq "$m" || die "Model '$m' is not pulled. Pull it deliberately: docker compose exec ollama ollama pull $m"
done

# 4. Ollama credential + harness. Import upserts by fixed id; n8n needs a restart to register webhooks.
log "Importing the Ollama credential and the spike workflows."
printf '[{"id":"%s","name":"Spike Ollama","type":"ollamaApi","data":{"baseUrl":"http://ollama:11434"}}]' "$CRED_ID" \
  | spike_dc exec -T n8n sh -c 'cat > /tmp/spike-cred.json'
n8n_cli import:credentials --input=/tmp/spike-cred.json >/dev/null 2>&1 || die "Credential import failed."
spike_dc exec -T n8n rm -f /tmp/spike-cred.json
n8n_cli import:workflow --separate --input=/spike/ >/dev/null 2>&1 || die "Spike workflow import failed."
for id in "${WF_IDS[@]}"; do n8n_cli publish:workflow --id="$id" >/dev/null 2>&1 || die "Publishing $id failed."; done
spike_dc restart n8n >/dev/null
wait_healthy n8n 180
waited=0
until [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -X POST "$N8N_URL/webhook/spike-echo" -H 'Content-Type: application/json' -d '{"query":"ping"}')" = "200" ]; do
  [ "$waited" -lt 90 ] || die "Webhook $N8N_URL/webhook/spike-echo not live after 90s. Check: docker compose logs n8n"
  sleep 3; waited=$((waited + 3))
done
log "Harness live at $N8N_URL/webhook/spike-orchestrator"

unload_all() {
  local m
  for m in $(curl -s "$OLLAMA_URL/api/ps" | jq -r '.models[].name'); do
    curl -s "$OLLAMA_URL/api/generate" -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null
  done
  sleep 2
}
runner_starts() { spike_dc logs ollama 2>/dev/null | grep -c 'msg="loaded runners"' || true; }
ps_note() { # label file: loaded size, context and processor split
  { echo "## $1"; curl -s "$OLLAMA_URL/api/ps" | jq -c '.models[] | {name,size,size_vram,context_length,expires_at}'; spike_dc exec -T ollama ollama ps; } >>"$2"
}

# 5. Matrix
for m in ${MODELS//,/ }; do
  f="${m//[:\/]/_}"
  log "=== $m: unload, load (num_ctx 8192, keep_alive 30m)"
  unload_all
  curl -s --max-time 600 "$OLLAMA_URL/api/generate" \
    -d "{\"model\":\"$m\",\"prompt\":\"hi\",\"stream\":false,\"keep_alive\":\"30m\",\"options\":{\"num_ctx\":8192,\"num_predict\":1}}" >/dev/null
  : >"$OUT/$f.ps.txt"
  ps_note "after warm-up" "$OUT/$f.ps.txt"
  base_starts="$(runner_starts)"
  for p in ${PATHS_RUN//,/ }; do
    uv run "$SPIKE_DIR/toolcall_v1.py" run --path "$p" --model "$m" --prompts "$SPIKE_DIR/prompts.jsonl" \
      --out "$OUT" --limit "$LIMIT" --ollama "$OLLAMA_URL" --n8n "$N8N_URL" | tee -a "$OUT/$f.$p.log"
    ps_note "after $p path" "$OUT/$f.ps.txt"
  done
  # U4: runner starts since warm-up. 0 means neither path forced a reload (settings agree).
  echo "runner_starts_after_warmup: $(( $(runner_starts) - base_starts ))" | tee -a "$OUT/$f.ps.txt"
  # Reader profile and U12 (HTTP Request Tool + $fromAI) one-shot smokes, n8n only
  case ",$PATHS_RUN," in *,n8n,*)
    for prof in reader u12; do
      sys="$(printf 'You are a helpful assistant. Use the tools for vault requests.')"
      [ "${m#qwen3}" != "$m" ] && sys="/no_think $sys"
      jq -n --arg m "$m" --arg s "$sys" --arg p "Search my notes for the Lisbon trip itinerary." '{model:$m,system:$s,prompt:$p}' \
        | curl -s --max-time 900 -X POST "$N8N_URL/webhook/spike-$prof" -H 'Content-Type: application/json' -d @- \
        | jq -c --arg prof "$prof" --arg m "$m" '{profile:$prof,model:$m,tools:[.steps[]?.tool],output:(.output // "")[0:120]}' \
        | tee -a "$OUT/smoke.jsonl"
    done ;;
  esac
done

log "Summary (also saved to $OUT/table.md):"
uv run "$SPIKE_DIR/toolcall_v1.py" summarize --out "$OUT" --models "$MODELS" | tee "$OUT/table.md"
