#!/usr/bin/env bash
# Phase 2a: verify Speaches health + GPU, download missing models, round-trip smoke test.
# Idempotent: safe to re-run. Config comes from .env (see .env.example).
# Starts the service itself (no-op if it is already running).
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

require_cmd docker
require_cmd curl
load_env

STT_MODEL="${SPEACHES_STT_MODEL:-Systran/faster-whisper-small}"
TTS_MODEL="${SPEACHES_TTS_MODEL:-speaches-ai/Kokoro-82M-v1.0-ONNX}"
VOICE="${SPEACHES_TTS_VOICE:-af_heart}"
HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
API="http://${HOST}:${SPEACHES_PORT:-8000}"
PHRASE="The quick brown fox jumps over the lazy dog."

# 1. Start (no-op if running) and wait for health
dc --profile voice up -d speaches >/dev/null || die "docker compose could not start speaches. Inspect: docker compose logs speaches"
log "Waiting for speaches to be healthy..."
wait_healthy speaches "${SPEACHES_WAIT_TIMEOUT:-120}"
log "Container healthy."

# 2. GPU visibility inside the container
if gpu="$(dc exec -T speaches nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>&1)"; then
  log "GPU visible in container: $gpu"
else
  die "nvidia-smi failed inside the speaches container: $gpu
Check the NVIDIA driver and container toolkit (Linux) or Docker Desktop WSL2 GPU support (Windows), then: docker compose --profile voice up -d --force-recreate speaches"
fi

# 3. Download models only if missing (GET /v1/models lists locally downloaded models)
have_model() {
  curl -fsS --max-time 30 "$API/v1/models" | tr -d ' \n' | grep -Fq "\"id\":\"$1\""
}
for m in "$STT_MODEL" "$TTS_MODEL"; do
  if have_model "$m"; then
    log "Model present: $m"
  else
    log "Downloading model: $m"
    curl -fsS --max-time 900 -X POST "$API/v1/models/$m" >/dev/null \
      || die "Failed to download '$m' via $API/v1/models/$m. Check the model ID and internet access; see: docker compose logs speaches"
    have_model "$m" || die "Model '$m' not listed by $API/v1/models after download."
    log "Downloaded: $m"
  fi
done

# 4. Round-trip smoke test: TTS -> wav -> STT
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
wav="$tmp/tts.wav"

log "Smoke test: TTS ($TTS_MODEL, voice $VOICE)"
log "Input text:  $PHRASE"
curl -fsS --max-time 300 "$API/v1/audio/speech" \
  -H 'Content-Type: application/json' \
  -d "{\"model\":\"$TTS_MODEL\",\"voice\":\"$VOICE\",\"input\":\"$PHRASE\",\"response_format\":\"wav\"}" \
  -o "$wav" || die "TTS request failed. Inspect: docker compose logs speaches"
[ "$(wc -c < "$wav")" -gt 1000 ] || die "TTS returned a suspiciously small file: $(head -c 300 "$wav")"
[ "$(head -c 4 "$wav")" = "RIFF" ] || die "TTS output is not a WAV file: $(head -c 300 "$wav")"
log "TTS OK: $(wc -c < "$wav") bytes"

log "Smoke test: STT ($STT_MODEL)"
resp="$(curl -fsS --max-time 300 "$API/v1/audio/transcriptions" \
  -F "file=@$wav" --form-string "model=$STT_MODEL" --form-string "response_format=json")" \
  || die "Transcription request failed. Inspect: docker compose logs speaches"
text="$(printf '%s' "$resp" | sed -n 's/.*"text" *: *"\(.*\)"[^"]*$/\1/p')"
log "Transcript:  $text"
[ -n "${text// /}" ] || die "Transcript is empty. Raw response: ${resp:0:300}"

log "Speaches setup complete."
