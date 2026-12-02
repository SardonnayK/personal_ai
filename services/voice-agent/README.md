# voice-agent

Full-duplex voice agent: Pipecat 1.17 + SmallWebRTC, Silero VAD with barge-in, STT/TTS via
Speaches and LLM via Ollama (function calling). It is the voice instance of the orchestrator
`sol`: its system prompt and all vault access come from vault-svc, and long jobs are delegated to
subagents through the n8n `run-subagent` workflow. It never touches the vault directly.

Open `http://<host>:${VOICE_PORT}/client/` (Pipecat's prebuilt client). Microphone access
needs `localhost` or HTTPS.

## Environment

| Variable | Default | Notes |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://ollama:11434` | `/v1` is appended if missing |
| `LOCAL_MODEL` | `qwen3:8b` | the one local model tag (shared with n8n); must support tools. `qwen3*` gets `reasoning_effort: "none"` on every Ollama request (the only switch that turns thinking off on `/v1`; `think` is ignored there) plus `/no_think` in the system message as a backup |
| `SPEACHES_BASE_URL` | `http://speaches:8000/v1` | |
| `STT_MODEL` | `Systran/faster-whisper-small` | |
| `TTS_MODEL` | `speaches-ai/Kokoro-82M-v1.0-ONNX` | |
| `TTS_VOICE` | `af_heart` | |
| `VAULT_SVC_URL` | `http://vault-svc:8080` | |
| `VAULT_SVC_TOKEN_VOICE` | required, 32+ chars | bearer token (scope `agent`, pinned to `sol`) |
| `N8N_RUN_SUBAGENT_URL` | `http://n8n:5678/webhook/run-subagent` | `delegate` posts here |
| `JOB_TOKEN` | required, 32+ chars | sent to n8n as `X-Job-Token`, and required on `POST /internal/jobs/{id}` (empty refuses every nudge) |
| `VOICE_CALLBACK_BASE` | `http://voice-agent:7860` | how n8n reaches this service; `callback_url` is `<base>/internal/jobs/<job_id>` |
| `LULL_SECONDS` | `6` | quiet period before a pending result is raised |
| `VOICE_PORT` | `7860` | listens on `0.0.0.0` |
| `ICE_SERVERS` | empty | JSON list of `{urls, username?, credential?}`; empty = host candidates only |
| `ICE_TRANSPORT_POLICY` | `all` | `relay` forces TURN-only; requires a `turn:` entry |
| `VOICE_ALLOWED_ORIGINS` | empty | extra browser origins, comma-separated (for example `https://box.tailnet.ts.net`). `http://localhost:${VOICE_PORT}` and `http://127.0.0.1:${VOICE_PORT}` are always allowed; a request with any other `Origin` gets 403, and the same list is passed to the runner as `--allowed-origins` (CORS) |
| `VOICE_ALLOWED_HOSTS` | empty | extra `Host` names, comma-separated (for example the Tailscale name). `localhost` and `127.0.0.1` are always allowed; anything else gets 400 (blocks DNS rebinding). `/internal/*` additionally accepts `voice-agent` |
| `VOICE_AUTH_USER` / `VOICE_AUTH_PASSWORD` | empty | HTTP basic auth on everything except `/internal/*` and `/health`; on only when both are set. Off by default for localhost; turn it on (and add the Tailscale host to the two lists above) before exposing the port over Tailscale |
| `LOG_LEVEL` | `INFO` | |

Invalid `ICE_SERVERS`, or `relay` without a TURN entry, stops startup with an error. So does a
`JOB_TOKEN` or `VAULT_SVC_TOKEN_VOICE` that is empty or shorter than 32 characters, or only one of
`VOICE_AUTH_USER` / `VOICE_AUTH_PASSWORD`.

Only one voice session can be live: a second `/start` or new offer gets 409 until it ends.

`num_ctx` 8192 and keep-alive 30m are not set here: Ollama's `/v1` endpoint ignores them per
request, so they come from the server (`OLLAMA_CONTEXT_LENGTH`, `OLLAMA_KEEP_ALIVE`), the same
values n8n uses, so Ollama never reloads the model.

Example (local coturn over TCP):

```
ICE_SERVERS=[{"urls":"turn:coturn:3478?transport=tcp","username":"u","credential":"p"}]
ICE_TRANSPORT_POLICY=relay
```

Notes: aiortc uses only the first STUN and first TURN entry; a `turn:` URL without
`?transport=` defaults to UDP. The same list is returned to the browser by `/start`.
No Google STUN is used on either side.

## Orchestrator behaviour

**Prompt.** At session start `GET /agents/sol/prompt?instance=voice&head=voice&session=voice:<id>`
returns the system message, which becomes the first message of the LLM context (the reply's
`greeting` and `tts_voice` are used too). If vault-svc is down a minimal fallback prompt is used
and the tools report errors.

**Tools** (exactly the 6 of `config/tool-profiles.json`): `search_notes`, `read_note`,
`write_note`, `confirm_write`, `log_today` call vault-svc with the voice token. `write_note` on an
existing human note returns `needs_confirmation` plus a token; the model asks the owner and calls
`confirm_write` only after a yes in a later turn. `delegate(agent, task, edit_paths)` posts
`{job_id, agent, task, caller:"voice", session_id, turn_id, edit_paths, callback_url}` to n8n
(`X-Job-Token`) and speaks "On it." directly (`TTSSpeakFrame`, tool result with `run_llm=False`),
so there is no second LLM pass. If n8n does not answer 202 it speaks "I couldn't start that job."

**Turn log.** Every user and assistant turn is posted to `POST /turns` (`head=voice`, session id,
client-generated `turn_id`), in order, without blocking the conversation. Tools wait for the
backlog first, because confirmations and write grants are checked against logged turns.

**Background results (D8).** Finished jobs live in vault-svc's pending queue, not here.
- Every LLM run re-reads `GET /pending/block` into the end of the system message, so the model
  can mention a result when the talk touches it.
- When the bot has stopped speaking and there has been no speech for `LULL_SECONDS`, the agent
  fetches the oldest undelivered result (from any session) and injects an instruction to raise it
  in one or two sentences, then runs the LLM. One result per lull; it never fires while the user
  or the bot is speaking, and a result is raised at most once per session. Results left over from
  an earlier session are raised at the first lull of a new one.
- The model ends the reply that mentions a result with `[delivered:<job_id>]`. The marker is
  stripped before TTS (as are `<think>` blocks) and `POST /pending/{job_id}/delivered` is called.
  Until then the result stays pending.
- `POST /internal/jobs/{job_id}` is the nudge from n8n: header `X-Job-Token` (401 without it),
  answers `202`, re-reads the pending block and starts the lull timer. It carries no result.
- `GET /internal/status` returns `{"voice_live": bool, "since": <iso or null>}`; n8n uses it to
  route `auto` subagents.

**Context.** Before each LLM run the messages are trimmed (oldest turns first, system message
kept) to at most 7,600 estimated tokens, counting 800 tokens for the tool schemas.

## Regression note: DTLS handshake hang (cryptography 51 / OpenSSL 4.1)

Symptom: ICE completes, DTLS stays in `connecting`, the peer connection times out after ~12 s
and no audio flows (also with host candidates only, so not a TURN problem). Cause:
`cryptography` 51 bundles OpenSSL 4.1.1, which offers DTLS 1.3 with a post-quantum key share
(~1650-byte ClientHello); aiortc 1.17 reads its DTLS output with `bio_read(1500)` and splits
the datagram (upstream aiortc#1525, fix proposed in #1524). `voice_agent.dtls` caps aiortc's
DTLS at 1.2 at startup (largest flight ~780 bytes). Remove it once aiortc ships #1524 and
`pyproject.toml` requires that release. `tests/test_dtls.py` fails if the cap stops working.
Clients that are also aiortc (e.g. `scripts/webrtc_test.py`) need their own fix only if they
still negotiate DTLS 1.3.

## Health check

`GET /health` returns `{"status":"ok"}` (added by this service; the runner's own
`GET /status` also works). The image has a built-in `HEALTHCHECK` using it.

## Develop

```
uv sync
uv run pytest
uv run ruff check && uv run ruff format --check
docker build -t voice-agent:dev .
docker run --rm -p 7860:7860 voice-agent:dev
```
