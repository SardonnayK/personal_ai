# Component verification: personal AI stack brief

Accessed 2026-12-02 (UTC). Target host: Windows + Docker Desktop (WSL2), RTX 2080 Super 8 GB (Turing, sm_75), 32 GB RAM, offline after first pull.

Labels: **[V]** verified from a source read this session (URL given). **[I]** inferred (reasoning or arithmetic, not stated by a source).

## Summary

| # | Item | Exists? | Pin (image:tag / version) | Works on target? | Brief claim wrong or unsubstantiated |
|---|------|---------|---------------------------|------------------|--------------------------------------|
| 1 | Ollama + `hermes3:8b` + `nomic-embed-text` | yes | `ollama/ollama:0.40.19` | Yes (CC 7.5 supported, driver 550+) | "~5.2 GB VRAM" is low for fp16 KV at 8k: expect ~5.7-6.0 GiB (~5.2-5.5 with q8_0 KV). Default context is 4k unless set. |
| 2 | Speaches | yes (repo `speaches-ai/speaches`, formerly faster-whisper-server) | `ghcr.io/speaches-ai/speaches:0.9.0-rc.3-cuda-12.6.3` (or `0.8.3-cuda-12.6.3`) | Yes; Turing fine. Kokoro ONNX-GPU + CTranslate2 | `latest-cuda` is stale (= 0.8.1). Realtime API exists but barge-in is incomplete. Voice `af_heart`, model IDs are not what the brief's names imply. |
| 3 | Pipecat | yes | `pipecat-ai==1.17.0` (Python >=3.11) | Yes, but Docker Desktop UDP/ICE needs a plan | Brief omits: 1.x API renames, Google STUN leak via prebuilt client, `OpenAITTSService` rejects Kokoro voices. |
| 4 | n8n | yes | `docker.n8n.io/n8nio/n8n:3.4.2` (also Docker Hub `n8nio/n8n:3.4.2`) | Yes | "Strict offline" needs more than the 5 known vars. Owner setup is still a local wizard (no external account) unless env-managed. |
| 5 | "Hermes Agent" | yes, but it is Nous Research `NousResearch/hermes-agent` | `nousresearch/hermes-agent:v0.23.6` | Image runs; **local 8B at its 64k minimum context does not fit 8 GB VRAM** | "Herald" is a community plugin, not an Android app. Hermex (iOS) exists but is third-party. "Grok-inspired roster UI" and "native apps" unsubstantiated as official. Telegram/WhatsApp need internet. |
| 6 | DeepSeek Harness (DSH) | yes | npm `@deepseek-ai/dsh@0.2.2-rc.5` (alpha `0.2.3-alpha.3`), no image | Can use Ollama via "Custom model API" (OpenAI Chat Completions) | No official Docker image or Dockerfile. Developer preview with breaking changes. Needs Node >=24.9. |
| 7 | Tailscale | yes | `tailscale/tailscale:v1.104.7` / `stable` | Windows host app recommended on WSL2 | Needs a Tailscale account (or self-hosted Headscale); contradicts "zero accounts" unless clearly optional. |

## 1. Ollama, hermes3:8b, nomic-embed-text

- **Ollama image** [V]: Docker Hub `ollama/ollama`. `latest` = `0.40.19` (same digest `sha256:7e8c7ba3...`, published 2026-11-27); newer `0.40.20-rc1` is a pre-release (GitHub release `v0.40.20-rc1`, prerelease=true). Pin `ollama/ollama:0.40.19`. Sources: https://hub.docker.com/v2/repositories/ollama/ollama/tags/0.40.19, https://api.github.com/repos/ollama/ollama/releases.
- **Run facts** [V] https://docs.ollama.com/docker: `docker run -d --gpus=all -v ollama:/root/.ollama -p 11434:11434 --name ollama ollama/ollama`. API on 11434.
- **Docker Desktop + WSL2 GPU** [V] https://docs.docker.com/desktop/features/gpu/: needs an up-to-date NVIDIA WSL2 driver on Windows; page lists no NVIDIA Container Toolkit install step. `--gpus=all` / compose `deploy.resources.reservations.devices` works.
- **Turing support** [V] https://docs.ollama.com/gpu: compute capability 7.5 supported, driver 550+. RTX 2080 Super is not named; RTX 2080 / 2080 Ti are listed under 7.5 (same chip family, **[I]** for the Super).
- **`hermes3:8b`** [V] https://ollama.com/library/hermes3 and registry manifest `https://registry.ollama.ai/v2/library/hermes3/manifests/8b`:
  - Exists. Tags: `latest`/`8b` (4.7 GB), `3b` (2.0 GB), `70b`, `405b`. `latest` and `8b` share config digest `sha256:9dfddf59...`.
  - Quantization: **Q4_0** (`file_type` in the manifest config), 8.0B params, llama architecture. Model layer is 4,661,217,024 bytes (4.34 GiB).
  - Context: page says 128K. Ollama's own default is 4k for <24 GiB VRAM [V] https://docs.ollama.com/context-length, set with `OLLAMA_CONTEXT_LENGTH`.
  - Tool calling: page shows the "tools" badge; the template contains `.Tools` / `<tool_call>` handling [V manifest template blob]. Works through `/api/chat` (`tools`, `tool_calls`, role `tool`, streaming supported) [V] https://docs.ollama.com/capabilities/tool-calling and through `/v1/chat/completions` (tools + streaming supported, `tool_choice` not supported) [V] https://docs.ollama.com/api/openai-compatibility.
  - The OpenAI-compatible endpoint cannot set context size [V same page]: set it server-side with `OLLAMA_CONTEXT_LENGTH` or bake `PARAMETER num_ctx` into a Modelfile.
- **`nomic-embed-text`** [V] https://ollama.com/library/nomic-embed-text: exists, 274 MB, tags `latest` = `v1.5`, `137m-v1.5-fp16`; page states 2K context, embeddings only. Use `POST /api/embed` with `{"model","input"}` (or `/v1/embeddings`).
- **VRAM check for hermes3:8b Q4_0 + 8k context** [I]:
  - Weights 4.34 GiB. Llama-3.1-8B-shaped KV cache = 32 layers x 8 KV heads x 128 dim x 2 (K,V) x 2 bytes = 128 KiB/token, so 8,192 tokens = 1.0 GiB fp16 (about 0.5 GiB with `OLLAMA_KV_CACHE_TYPE=q8_0`).
  - Add roughly 0.3-0.6 GiB compute buffers: about 5.7-6.0 GiB fp16 KV, about 5.2-5.5 GiB with q8_0 KV. The brief's ~5.2 GB is reachable only with q8_0 KV; treat ~6 GiB as the planning number. With ~1.4 GB speech and the Windows desktop's own VRAM use, headroom on 8 GB is thin. Measure with `ollama ps` and `nvidia-smi`.
- **Env vars** [V] https://docs.ollama.com/faq: `OLLAMA_KEEP_ALIVE` (default 5m; use `-1` or `24h` to avoid reload latency), `OLLAMA_HOST` (default 127.0.0.1:11434), `OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE` (default f16), `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_NUM_PARALLEL` (default 1), `OLLAMA_NO_CLOUD=1` ("local only mode", disables Ollama cloud features). No telemetry variable is documented. Setting `OLLAMA_HOST=0.0.0.0:11434` inside the container for cross-container access is **[I]** (the official image likely sets it; set it explicitly).
- **Offline** [I]: `ollama pull` needs registry.ollama.ai once; after models are in the `ollama` volume nothing else is needed.

## 2. Speaches

- **Repo** [V] https://github.com/speaches-ai/speaches (MIT, pushed 2026-11-30; `fedirz/faster-whisper-server` returns 301 Moved Permanently, so renamed/moved). Docs: https://speaches.ai.
- **Releases** [V] GitHub API: latest non-draft release `v0.9.0-rc.3` (2025-12-27, `prerelease=false`); last "final-named" release `v0.8.3` (2025-09-19).
- **Image** [V] GHCR registry tag list (`https://ghcr.io/v2/speaches-ai/speaches/tags/list`) and https://speaches.ai/installation/:
  - Tags exist per version: `0.9.0-rc.3-cuda`, `0.9.0-rc.3-cuda-12.4.1`, `0.9.0-rc.3-cuda-12.6.3`, `0.9.0-rc.3-cpu`; same for `0.8.3` (`cuda`, `cuda-12.4.1`, `cuda-12.6.3`, `cpu`).
  - **Moving tags are stale**: `latest-cuda`, `0-cuda`, `0.8-cuda` all resolve to digest `sha256:6ec12ebf...` = `0.8.1-cuda`. `latest-cuda-12.6.3` = `0.8.3-cuda-12.6.3` (`sha256:c0da392c...`). The docs' `latest-cuda` and the compose file's `latest-cuda-12.6.3` therefore point to different versions.
  - Unsuffixed `*-cuda` images build on `nvidia/cuda:12.9.1-cudnn-runtime-ubuntu24.04` [V Dockerfile at v0.9.0-rc.3]; the `-cuda-12.6.3` variant uses CUDA 12.6.3 base [V compose.cuda.yaml]. CUDA 12.9 needs a newer Windows driver than 12.6 **[I]**; prefer `-cuda-12.6.3` on WSL2.
  - Recommended pin: `ghcr.io/speaches-ai/speaches:0.9.0-rc.3-cuda-12.6.3` (`sha256:5c6206a3...`) if you want `PRELOAD_MODELS`; `0.8.3-cuda-12.6.3` (`sha256:c0da392c...`) for the final-named release.
- **Ports/runtime** [V] compose.yaml and Dockerfile: container port 8000 (`UVICORN_PORT=8000`, `UVICORN_HOST=0.0.0.0`), health `GET /health`, runs as user `ubuntu` (uid 1000). Hugging Face cache volume path `/home/ubuntu/.cache/huggingface/hub` (named volume `hf-hub-cache` in the official compose). A bind mount must be writable by uid 1000.
- **GPU** [V] `docker run --gpus=all` or compose GPU reservation. Dependencies: `ctranslate2`, `faster-whisper`, `kokoro-onnx[gpu]` with `onnxruntime-gpu` on x86_64 [V pyproject]. Turing is supported by these stacks **[I]**; verify with first transcription and `nvidia-smi`.
- **Endpoints** [V] speaches.ai docs and source routers:
  - `POST /v1/audio/transcriptions` (multipart `file`, `model`). STT model ID `Systran/faster-whisper-small` [V https://speaches.ai/usage/speech-to-text/].
  - `POST /v1/audio/speech` JSON `{"model","voice","input","response_format","speed"}`. Kokoro model ID `speaches-ai/Kokoro-82M-v1.0-ONNX`, voice e.g. `af_heart`; formats `mp3`, `flac`, `wav`, `pcm` (`opus`, `aac` unsupported); speed 0.5-2.0 [V router source v0.8.3 + https://speaches.ai/usage/text-to-speech/]. Unknown OpenAI voice names (`alloy`...) are silently remapped to the first Kokoro voice, "may be removed without warning" [V source].
  - Model management: `GET /v1/models`, `GET /v1/registry` (queries Hugging Face, needs internet), `POST /v1/models/{model_id}` (download), `DELETE /v1/models/{model_id}`, `GET /v1/audio/voices`; `GET/POST/DELETE /api/ps/{model_id}` load/unload models in memory [V router source].
  - Realtime [V https://speaches.ai/usage/realtime-api/]: WebSocket `/v1/realtime` (query `model`, `intent=conversation|transcription`, `language`, `transcription_model`); also a WebRTC router and a browser console served at `/v1/realtime/` in 0.9.0-rc.3 [V main.py]. Documented limits: `response.cancel` and `conversation.item.truncate` unsupported, "interruption handling is incomplete". Do not rely on it for barge-in; Pipecat owns that.
- **Download/preload** [V]:
  - CLI: `uvx speaches-cli model download speaches-ai/Kokoro-82M-v1.0-ONNX` and `... Systran/faster-whisper-small`, with `SPEACHES_BASE_URL=http://localhost:8000`.
  - API: `curl -X POST http://localhost:8000/v1/models/Systran/faster-whisper-small` (route verified in source; the docs use the CLI). This avoids needing `uvx` in the setup script.
  - Env: `PRELOAD_MODELS=["Systran/faster-whisper-small","speaches-ai/Kokoro-82M-v1.0-ONNX"]` (JSON list) downloads at startup, **only in 0.9.0-rc.x** (absent in v0.8.3 `config.py`). It downloads; it does not load into VRAM.
- **Model unload TTL** [V]: in 0.9.0-rc.3 `STT_MODEL_TTL=300`, `TTS_MODEL_TTL=300` (seconds, `-1` = never unload), `VAD_MODEL_TTL=-1`. In 0.8.3 the equivalent is `WHISPER__TTL` (nested delimiter `__`) **[I from source: `WhisperConfig.ttl`]**. Set `-1` to avoid a cold start after 5 idle minutes.
- **Other env** [V https://speaches.ai/configuration/]: `API_KEY`, `LOG_LEVEL` (default `debug`), `CHAT_COMPLETION_BASE_URL` (default `http://localhost:11434/v1`, used only by the realtime API) with `CHAT_COMPLETION_API_KEY`, `ENABLE_UI` (Gradio, default true).
- **Telemetry / offline** [V Dockerfile]: image already sets `DO_NOT_TRACK=1`, `GRADIO_ANALYTICS_ENABLED=False`, `DISABLE_TELEMETRY=1`, `HF_HUB_DISABLE_TELEMETRY=1`. OpenTelemetry export is off unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set [V config docs]. `HF_HUB_OFFLINE=1` is not documented by Speaches; it is the standard Hugging Face Hub variable and should stop network lookups when models are cached **[I]**; leave it off during the download step, test with it on afterwards. `ENABLE_UI=false` removes the Gradio UI if you want the smallest surface **[I]**.
- **VRAM** [I]: not documented. whisper-small is ~244M params and Kokoro-82M ONNX ~0.3 GB, so plausible total with CUDA context is ~1-1.8 GB; the brief's ~1.4 GB is unmeasured. Measure after first request.

## 3. Pipecat

- **Version** [V] GitHub release `v1.17.0` (2026-11-22), PyPI `pipecat-ai` 1.17.0, Python >=3.11 (https://pypi.org/pypi/pipecat-ai/json). Pin `pipecat-ai==1.17.0`.
- **API generation** [V examples at tag v1.17.0, https://github.com/pipecat-ai/pipecat/tree/v1.17.0/examples]: 1.x uses `PipelineWorker`/`WorkerRunner` (from `pipecat.pipeline.worker`, `pipecat.workers.runner`), `LLMContext` + `LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()))`, and `Settings` objects (e.g. `OLLamaLLMService.Settings(model=..., system_instruction=...)`); the `model=` constructor args are deprecated. VAD lives on the user aggregator, not the transport [V https://docs.pipecat.ai/api-reference/server/utilities/turn-management/user-turn-strategies]. Older tutorials (PipelineTask/PipelineRunner, `vad_analyzer` in `TransportParams`) will not match.
- **Local WebRTC** [V https://docs.pipecat.ai/api-reference/server/services/transport/small-webrtc, `run.py` at v1.17.0]: `SmallWebRTCTransport` needs no cloud service or API key. Easiest path is the development runner: `from pipecat.runner.run import main` then `python bot.py -t webrtc --host 0.0.0.0 --port 7860` (defaults: host `localhost`, port 7860). It serves `POST /start`, `POST/PATCH /api/offer`, and the prebuilt UI at `/client/`. A bot module exposes `async def bot(runner_args)` using `create_transport(runner_args, transport_params)` with `"webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True)`.
- **Extras** [V pyproject at v1.17.0]: `pipecat-ai[webrtc,runner]`. `webrtc` = `aiortc`, `opencv-python-headless`; `runner` = `uvicorn`, `fastapi`, `pipecat-ai-prebuilt>=1.4.0`. `silero` extra is empty (Silero ONNX ships in the wheel; `onnxruntime` is a core dependency). `openai` extra = `httpx[http2]` (OpenAI SDK is core). `ollama` extra is empty. Default stop strategy `LocalSmartTurnAnalyzerV3` is also covered by core `onnxruntime` and a bundled `.onnx` [V pyproject package-data]. Install line: `pipecat-ai[webrtc,runner,silero,openai,ollama]==1.17.0`.
- **Prebuilt browser client** [V]: PyPI `pipecat-ai-prebuilt` 1.5.0 (all transports; mounted at `/client` by the runner) and the older `pipecat-ai-small-webrtc-prebuilt` 2.5.0 (SmallWebRTC only). Both are static bundles served from the Python process. I unpacked 1.5.0: no `fonts.googleapis`/CDN references; assets are local.
- **External call to avoid** [V `run.py` lines ~870-880 and bundle]: the prebuilt client sends `enableDefaultIceServers: true`. If the runner has no `--ice-servers`/`PIPECAT_ICE_SERVERS`, `/start` returns `stun:stun.l.google.com:19302` to the browser (browser-side outbound to Google). To prevent it, start the runner with a non-Google entry, e.g. `PIPECAT_ICE_SERVERS=stun:agent-voice:3478` pointing at a local coturn, or a placeholder like `stun:127.0.0.1:3478` (**[I]** unreachable STUN just times out). The bot side passes `ice_servers=[]` (no default Google STUN) [V `connection.py`].
- **Docker Desktop caveat** [I, supported by https://docs.pipecat.ai/api-reference/server/services/transport/small-webrtc ("ICE servers are optional on a local network") and the absence of any documented UDP port-range setting]: aiortc gathers host candidates on the container's bridge IP with ephemeral UDP ports, which a Windows browser cannot reach. Options: (a) run the voice agent with Docker Desktop host networking (needs the opt-in feature), (b) run the voice agent natively in WSL2 with mirrored networking, (c) add a TURN server (coturn) in compose and pass it through `PIPECAT_ICE_SERVERS` with `username`/`credential`. Test this first; it is the highest-risk item in Phase 2. Browsers also require HTTPS or `localhost` for microphone access [V docs].
- **Silero VAD** [V source]: `from pipecat.audio.vad.silero import SileroVADAnalyzer`; `SileroVADAnalyzer(params=VADParams(confidence=0.7, start_secs=0.2, stop_secs=0.2, min_volume=0.6))` (defaults shown; sample rate 8000 or 16000). Docs advise leaving `stop_secs` alone and tuning end-of-turn via stop strategies.
- **Barge-in** [V user-turn-strategies doc]: `user_turn_strategies=UserTurnStrategies(start=[...], stop=[...])` in `LLMUserAggregatorParams`. Default start strategies `VADUserTurnStartStrategy()` + `TranscriptionUserTurnStartStrategy()`; each start strategy has `enable_interruptions=True` by default; `MinWordsUserTurnStartStrategy(min_words=N)` reduces false barge-in. `allow_interruptions` is not documented in 1.x. Echo caveat **[I]**: browser echo cancellation handles loudspeaker feedback; Speaches docs also warn about TTS being re-transcribed.
- **Services against Speaches / Ollama** [V source]:
  - LLM: `from pipecat.services.ollama.llm import OLLamaLLMService`; defaults `base_url="http://localhost:11434/v1"`, `api_key="ollama"`; subclass of `OpenAILLMService`; function calling shown in `examples/function-calling/function-calling-ollama.py` (`LLMContext(tools=[fn])`, handlers take `FunctionCallParams`). Model name goes in `Settings(model="hermes3:8b")`. Context window cannot be set from the client (see item 1).
  - STT: `OpenAISTTService(base_url="http://speaches:8000/v1", api_key="x", settings=OpenAISTTService.Settings(model="Systran/faster-whisper-small"))`; default model name is `gpt-transcribe`, so set it. Segmented (VAD-gated request per utterance), not streaming; the realtime STT class targets `wss://api.openai.com/v1/realtime` by default and was not tested against Speaches.
  - TTS: `OpenAITTSService` **hard-rejects voices outside OpenAI's list** (`alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `fable`, `marin`, `nova`, `onyx`, `sage`, `shimmer`, `verse`), so `voice="af_heart"` fails with an `ErrorFrame`. It requests `response_format="pcm"` and expects 24 kHz [V tts.py]. Workarounds: (1) subclass and relax the voice check, (2) pass `alloy` and rely on Speaches' remap (fragile, "may be removed"), (3) write a small `TTSService` that calls `/v1/audio/speech` with `pcm`. Kokoro native rate is 24 kHz **[I]**; Speaches `sample_rate` param exists.
  - Alternative: in-process `pipecat-ai[whisper]` / `[kokoro]` services exist (`kokoro-onnx`, downloads models from GitHub release URLs on first run [V kokoro/tts.py]); they would duplicate what Speaches does and bypass its GPU residency.
- **Telemetry** [I]: Pipecat has no default telemetry; OpenTelemetry tracing is opt-in. Not verified against a privacy statement.

## 4. n8n

- **Versions** [V]: GitHub latest `n8n@3.4.2` (2026-12-02); Docker Hub tags `3.4.2`, `stable`, `latest` share digest `sha256:bcd52643...`; `2` tracks 2.x (`2.50.6`), `1.123.103` is the 1.x line; `n8n@3.5.1` is a pre-release (`beta`/`next`). No `3` tag (404). Image: `docker.n8n.io/n8nio/n8n:3.4.2` (Docker Hub mirror `n8nio/n8n:3.4.2`). Pin `3.4.2`, not `latest`: n8n ships multiple majors on the same day.
- **Runtime facts** [V source/docs]: port 5678; data dir `/home/node/.n8n`; runs as `node` (uid 1000); `docker exec -u node` for CLI.
- **Telemetry and cloud env vars** — all [V] from `packages/@n8n/config/src/configs/*.config.ts` at tag `n8n@3.4.2` and https://docs.n8n.io/hosting/configuration/environment-variables/deployment/:

| Variable | Default | Set to | Purpose |
|---|---|---|---|
| `N8N_DIAGNOSTICS_ENABLED` | true | `false` | anonymous telemetry (also disables Ask AI in Code node) |
| `N8N_VERSION_NOTIFICATIONS_ENABLED` | true | `false` | version check against api.n8n.io |
| `N8N_VERSION_NOTIFICATIONS_WHATS_NEW_ENABLED` | true | `false` | "what's new" fetch (extra, not in the brief) |
| `N8N_TEMPLATES_ENABLED` | true | `false` | template library (`N8N_TEMPLATES_HOST` default `https://api.n8n.io/api/`) |
| `N8N_PERSONALIZATION_ENABLED` | true | `false` | onboarding survey |
| `N8N_HIRING_BANNER_ENABLED` | true | `false` | console banner |
| `N8N_DYNAMIC_BANNERS_ENABLED` | true | `false` | remote banners from `api.n8n.io/api/banners` (extra) |
| `N8N_AI_GATEWAY_ENABLED` | true | `false` | n8n AI gateway (extra; name per source) |
| `N8N_AI_ENABLED` | false | leave false | AI features |
| `N8N_COMMUNITY_PACKAGES_ENABLED` | true | `false` | stops npm registry lookups (default registry `https://registry.npmjs.org`) |
| `N8N_VERIFIED_PACKAGES_ENABLED` | true | `false` | verified community nodes list |
| `N8N_LICENSE_AUTO_RENEW_ENABLED` | true | `false` | license server `https://license.n8n.io/v1` (extra) |
| `N8N_DIAGNOSTICS_POSTHOG_API_HOST` | `https://ph.n8n.io` | n/a | covered by `N8N_DIAGNOSTICS_ENABLED=false` **[I]** |
| `N8N_SENTRY_DSN` / `N8N_FRONTEND_SENTRY_DSN` | empty | leave empty | error reporting off by default |

  The brief's four named flags plus `N8N_HIRING_BANNER_ENABLED` are all real; the extras above are what "strict offline" additionally needs. The editor UI may still request remote assets or the community-node/AI endpoints in other code paths **[I]**; confirm by watching egress once (e.g. block the container's internet and check logs).
- **Encryption key** [V `instance-settings.ts` at tag]: if `N8N_ENCRYPTION_KEY` is unset, n8n generates one (24 random bytes, base64) and stores it in `/home/node/.n8n/config`; if both exist and differ the process refuses to start ("Mismatching encryption keys"). So generate the key before first start, put it in the env file, and keep the volume. Changing it later orphans stored credentials.
- **Owner account** [V source]: the first-run owner setup is a local form (name, email, password); no external account or n8n.io registration. A paid-feature license key is optional (`N8N_LICENSE_ACTIVATION_KEY`). Env-managed owner is available: `N8N_INSTANCE_OWNER_MANAGED_BY_ENV=true`, `N8N_INSTANCE_OWNER_EMAIL`, `N8N_INSTANCE_OWNER_PASSWORD_HASH` (bcrypt) [V `instance-settings-loader.config.ts`]; first-name/last-name default `Instance`/`Owner`. Behavior of that path at runtime not exercised **[I]**.
- **Secure cookie** [V `auth.config.ts`]: `N8N_SECURE_COOKIE` defaults true; logging in over plain `http://` from another host (LAN IP, Tailscale name) fails unless set `false` or fronted by HTTPS. `http://localhost` works.
- **File access to the vault** [V `security.config.ts`, `nodes.config.ts`]: `N8N_RESTRICT_FILE_ACCESS_TO` defaults `~/.n8n-files`, so Read/Write Files nodes cannot touch `/vault` until `N8N_RESTRICT_FILE_ACCESS_TO=/vault`. `NODES_EXCLUDE` defaults to `n8n-nodes-base.executeCommand`, `n8n-nodes-base.localFileTrigger`.
- **CLI import** [V https://docs.n8n.io/hosting/cli-commands/ and `commands/import/workflow.ts`]: `docker exec -u node <ctr> n8n import:workflow --input=/path/file.json` or `--separate --input=/dir/`; flags `--userId`, `--projectId` (mutually exclusive), `--skipMigrationChecks`, `--activeState=false|fromJson`. Imported workflows are **deactivated** by default; `--activeState=fromJson` works only in queue/multi-main mode. In regular mode activate with `n8n publish:workflow --id=<id>` (the old `--all` is unsupported) and restart n8n, or toggle in the UI. The command looks up the owner user, so run it after the owner exists.

## 5. "Hermes Agent"

- **What it is** [V]: Nous Research's `NousResearch/hermes-agent`, "The agent that grows with you", MIT, ~267k stars, pushed 2026-12-02, latest release `v0.23.6` (2026-12-02) [https://api.github.com/repos/NousResearch/hermes-agent, https://github.com/NousResearch/hermes-agent]. Docs: https://hermes-agent.nousresearch.com/docs. It is a general terminal/messaging agent (TUI, gateway, cron, skills, memory), not a "bot roster" product, and it is unrelated to the Hermes 3 model apart from the lab name.
- **Docker** [V https://hermes-agent.nousresearch.com/docs/user-guide/docker (source `website/docs/user-guide/docker.md`), repo `docker-compose*.yml`]:
  - Official image `nousresearch/hermes-agent` on Docker Hub; tags `latest`, `stable`, `main`, `vX.Y.Z` (`v0.23.6`, same digest `sha256:0baca7f8...` as `latest`/`stable`; the docs text says `X.Y.Z`, but the Hub tag is `v0.23.6` and `0.23.6` returns 404). Pin `nousresearch/hermes-agent:v0.23.6`.
  - Data dir `/opt/data` (volume; `HERMES_HOME=/opt/data`); `HERMES_UID`/`HERMES_GID` remap the internal user; entrypoint is s6-overlay (`/init`), do not override.
  - Run: `docker run -d --name hermes -v ~/.hermes:/opt/data -p 8642:8642 nousresearch/hermes-agent gateway run`. Port 8642 = OpenAI-compatible API server + health, gated by `API_SERVER_ENABLED=true`; non-loopback requires `API_SERVER_HOST=0.0.0.0` and `API_SERVER_KEY` (>= 8 chars). Dashboard: `HERMES_DASHBOARD=1`, port 9119; a non-loopback dashboard bind fails closed without an auth provider (`HERMES_DASHBOARD_BASIC_AUTH_USERNAME` + `_PASSWORD` is the simple one; `HERMES_DASHBOARD_INSECURE` is now a no-op). Webapp (Hermes Desktop in a browser): `webapp.enabled: true`, port 9120 in `config.yaml`.
  - The repo's `docker-compose.yml` uses `network_mode: host` (not supported on Docker Desktop for Windows); `docker-compose.windows.yml` is the Windows variant but still passes the deprecated `--insecure` flag, so do not copy it verbatim **[I from the two files vs the docs warning]**.
  - Image Python is 3.14, amd64 + arm64 [V].
- **Local Ollama** [V https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup]: `config.yaml` `model: {default: "<model>", provider: "custom", base_url: "http://ollama:11434/v1"}`; API key may be blank/`no-key`. `HERMES_API_TIMEOUT`, `HERMES_STREAM_READ_TIMEOUT` exist. The guide's only tool-reliable model is `gemma4:31b`.
- **Hard blocker** [V `agent/model_metadata.py`: `MINIMUM_CONTEXT_LENGTH = 64_000`; the Ollama guide states "Hermes needs at least 64,000 tokens"]: agent init rejects local windows below 64k. For an 8B Llama-shaped model that is 8 GiB of fp16 KV (4 GiB q8_0), on top of 4.34 GiB weights **[I arithmetic]**. It does not fit in 8 GB next to voice. Options: run Hermes Agent against a smaller-KV model, spill to system RAM (slow), or skip the Hermes head.
- **Telegram** [V https://hermes-agent.nousresearch.com/docs/user-guide/messaging/telegram]: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS` (numeric IDs, comma-separated) in `~/.hermes/.env`; setup `hermes gateway setup`; default is outbound **polling** of Telegram's servers (no inbound port); webhook mode needs `TELEGRAM_WEBHOOK_URL` + `TELEGRAM_WEBHOOK_SECRET` and a public HTTPS endpoint; `TELEGRAM_PROXY` supported. **Requires internet and a Telegram account**, which conflicts with "100% local, no cloud accounts".
- **WhatsApp** [V https://hermes-agent.nousresearch.com/docs/user-guide/messaging/whatsapp]: built-in Baileys bridge (WhatsApp Web emulation), no Meta developer account; env `WHATSAPP_ENABLED=true`, `WHATSAPP_MODE=bot|self-chat`, `WHATSAPP_ALLOWED_USERS` (no `+`), group vars; pair with `hermes whatsapp` (QR in Linked Devices); session in `~/.hermes/platforms/whatsapp/session`. The page warns third-party bots are unsupported by WhatsApp (account-restriction risk). Also internet-dependent.
- **Brief's UI/mobile claims**:
  - "Grok-inspired bot roster UI": **unsubstantiated.** The repo has a desktop `hermes-bots` roster plugin (`apps/desktop/src/plugins/hermes-bots/`) and Grok integrations (xAI OAuth guide, `grok` skill), but no source calls the UI "Grok-inspired" [V repo tree].
  - Official clients [V https://github.com/NousResearch/hermes-agent, https://hermes-agent.nousresearch.com/]: TUI/CLI, web dashboard, Webapp, and **Hermes Desktop** (Electron: macOS dmg, Windows Store/exe; no Linux build). The site does not mention official mobile apps. Search results mention an official mobile beta (TestFlight/Firebase) and warn of fake look-alikes; that is secondary-source only and **not verified**.
  - **"Herald" (Android): not an app.** `plugin-catalog/hermes-herald.yaml` in the repo lists `hermes-herald` (repo `bennybuoy/hermes-herald`, tier `community`): a cross-profile agent-dispatch plugin with 12 tools [V]. No Android app named Herald was found.
  - **"Hermex" (iOS): exists, third-party.** App Store listing id 6767006319, developer Uzair Ansar, v2.2, iOS 18+, free, "Not affiliated with Nous Research"; connects to your own Hermes server [V https://apps.apple.com/app/id6767006319]. It needs the server reachable from the phone (LAN/Tailscale) and an App Store Apple ID.
  - Android alternatives (all community): Hermes Mobile on F-Droid `com.m57.hermescontrol`, `com.hermesagent.hermes_android`; plus a WebSocket "Hermes Mobile Adapter" plugin in the catalog (`geniok1980/hermes-mobile-adapter`) [V search results + `plugin-catalog/hermes-mobile.yaml`].
- **Telemetry** : not verified; no privacy statement read for the agent itself **[I: unknown]**. The default setup wizard offers Nous Portal and cloud providers; a local-only config needs `provider: custom` and no portal login.

## 6. DeepSeek Harness (DSH)

- **Exists** [V]: https://github.com/deepseek-ai/deepseek-harness ("DeepSeek Harness: Everything is a Plugin."), MIT, pushed 2026-11-28, latest tag `dsh-v0.2.3-alpha.3`. Built on Cordis (https://github.com/cordiverse/cordis) [V README]. Docs: https://deepseek-harness.github.io/deepseek-harness/. README flags a **developer preview** with "COMPATIBILITY-BREAKING CHANGES" and a safety notice.
- **Run** [V README]: `npx @deepseek-ai/dsh web` (Web UI on `http://127.0.0.1:3080`, tokenized URL printed at start), npm `@deepseek-ai/dsh` latest `0.2.2-rc.5`, alpha `0.2.3-alpha.3`, engines Node `>=24.9.0` [V npm registry]. From source: `pnpm install && pnpm run build && pnpm dsh web`. Equivalent CLI: `dsh --profile web --no-open --port 8080`.
- **Docker** [V repo tree, only one Dockerfile exists and it is a test fixture for sshd]: **no official image, Dockerfile or compose file.** You would write your own `node:24` image. Constraints from the Web app docs [V `docs/user/guide/index.md`]: default bind is loopback only; `--host` takes one concrete IP and **wildcard `0.0.0.0` is rejected**; for containers the docs bind the pod address (`--host "$(hostname -i | awk '{print $1}')"`), and remote browsers need `--trusted-host` for the authority they use and the printed launch token. `DSH_HOME` holds config and credentials; model/provider settings live in `$DSH_HOME/profiles/web/cordis.patch.yml`.
- **Local Ollama** [V `docs/user/guide/providers.md`]: Settings -> Models -> Add model provider -> **Custom model API**: provider ID, base URL, API protocol `openai-completions` (OpenAI Chat Completions), credential, models. File form:
  ```yaml
  - id: llm-pi-ai
    config:
      providers:
        ollama:
          apiKeyEnv: OLLAMA_API_KEY   # any non-empty dummy value
          api: openai-completions
          baseURL: http://ollama:11434/v1
          models:
            - id: hermes3:8b
  ```
  Credential handling for a dummy key is **[I]**. "Fetch available models" may work against Ollama's `/v1/models` (not guaranteed per the doc).
- **Telemetry/cloud** [V `docs/subsystems/product-telemetry.md`]: product telemetry (OTLP) is a Desktop analytics consumer; "Ordinary Web clients do not collect product events". Session telemetry is a separate opt-in plugin family **[I: from package names/notes, default not read in full]**. DeepSeek API key/account features are optional. `npx` and plugin install need npm registry access once.
- **Offline**: first install needs npm; after that the web profile talks only to the endpoints you configure **[I]**.
- **Alternatives**: not needed (project exists). The brief's description is accurate; its "sandboxes its workspace path to /vault" step is **[I]** plausible via the `workspace-write` permission preset (per secondary coverage), not verified in the repo docs.

## 7. Tailscale

- **Recommended pattern on this host** [V https://tailscale.com/docs/install/windows/wsl2]: run Tailscale on the **Windows host only**, not inside WSL2; running both breaks traffic from WSL2 through the Windows client. Reaching the stack from the tailnet then means connecting to the Windows machine's tailnet IP/name and the published ports (`11434`, `5678`, `7860`...) **[I]**; bind published ports to `0.0.0.0` on Windows (not only `127.0.0.1`) for this.
- **Sidecar alternative** [V https://tailscale.com/docs/features/containers/docker/docker-params]: image `tailscale/tailscale` (tags: `stable`, `latest`, `v1.104.7` as of 2026-11-12). Env: `TS_AUTHKEY`, `TS_STATE_DIR` (persistent volume), `TS_USERSPACE` (default userspace networking, works everywhere, slower), `TS_HOSTNAME`, `TS_SERVE_CONFIG` (mount as a directory), `TS_EXTRA_ARGS`, `TS_AUTH_ONCE` (default false = log in at every start). Kernel mode (`TS_USERSPACE=false`) needs `/dev/net/tun` and extra capabilities (`NET_ADMIN`; the page only says "additional capabilities").
- **Auth key required?** Not strictly: the page offers `TS_AUTHKEY`, OAuth client credentials (`TS_CLIENT_ID`/`TS_CLIENT_SECRET`) or workload identity federation. Interactive login via URL in container logs **[I, not stated on the page]**. Every path needs a Tailscale account on the hosted control plane (or a self-hosted Headscale server, **[I]** not covered here). So "no mandatory external accounts" holds only because Tailscale is optional; say so in the brief.
- **MTU** [V same WSL2 page]: if installed inside WSL2, default MTU 1280 is too small; `tailscaled` raises it to 1340.

## Brief claims: wrong or unsubstantiated

1. "`hermes3:8b` ... ~5.2 GB VRAM" (Layer table, section 2): real figure ~5.7-6.0 GiB with fp16 KV at 8k (weights alone 4.34 GiB); Ollama default context is 4k unless `OLLAMA_CONTEXT_LENGTH` is set. [V weights/Q4_0; I for total]
2. "Tuned specifically for structured tool-calling" via "Hermes Agent" head: Hermes Agent needs >= 64k context [V], which cannot fit with this model on 8 GB. The two "Hermes" names refer to different products (Hermes 3 model vs Nous `hermes-agent`).
3. "Grok-inspired bot roster UI": not found in official sources. [V absence in repo/docs; roster plugin exists]
4. "Native mobile apps (Herald on Android, Hermex on iOS)": Herald is a community agent-dispatch plugin, not an app; Hermex is a real but third-party iOS app (not affiliated with Nous). Android clients exist but are all community builds. [V]
5. "Built-in Telegram/WhatsApp bridges": real, but both depend on third-party cloud messaging (Telegram servers / WhatsApp Web protocol); incompatible with a strict "no cloud, no outbound" posture. [V]
6. "Speaches ... instant mid-sentence interruption": Speaches' own realtime API lists interruption handling as incomplete and `response.cancel` unsupported. Barge-in must come from Pipecat. [V]
7. Speaches image: `latest-cuda` is 0.8.1 (stale); the version-pinned CUDA 12.6.3 tags are the safe choice. Model preload via env (`PRELOAD_MODELS`) exists only in 0.9.0-rc.x. [V]
8. "Pipecat (WebRTC + Silero VAD)": the Pipecat OpenAI TTS service rejects Kokoro voice names, and the prebuilt client causes a Google STUN lookup unless ICE servers are overridden. Docker Desktop container networking is a likely WebRTC blocker. [V for the first two; I for the third]
9. "n8n in Strict Offline Isolation Mode ... via environment flags": the four/five known flags are real, but community-packages, "what's new", dynamic banners, AI gateway and license auto-renew also call out; `N8N_SECURE_COOKIE` and `N8N_RESTRICT_FILE_ACCESS_TO=/vault` are needed for the vault write step. [V]
10. "Generates n8n's local encryption key" in `setup-n8n.sh`: valid only before first start; n8n self-generates and persists a key otherwise, and a later mismatch aborts startup. [V]
11. `setup-dsh.sh` "Initializes DeepSeek Harness's Cordis plugin directory": no Docker deployment exists; the project is a Node >=24.9 developer preview that refuses wildcard bind. Config goes in `$DSH_HOME/profiles/<profile>/cordis.patch.yml`. [V]
12. Section 2 "no ... license registrations, or background telemetry" for Tailscale (optional mesh): requires a Tailscale account. [V]

## Not verified

- Measured VRAM for Speaches (whisper-small + Kokoro) and for hermes3 under Docker Desktop on this GPU.
- Whether `HF_HUB_OFFLINE=1` breaks anything in Speaches.
- Official Hermes mobile beta; Hermes Agent telemetry statements; DSH default telemetry state in the web profile.
- UDP/ICE behavior of aiortc inside Docker Desktop on this machine.
