# voice-agent

Full-duplex voice agent: Pipecat 1.17 + SmallWebRTC, Silero VAD with barge-in, STT/TTS via
Speaches, LLM via Ollama (function calling), and tools over a markdown vault.

Open `http://<host>:${VOICE_PORT}/client/` (Pipecat's prebuilt client). Microphone access
needs `localhost` or HTTPS.

## Environment

| Variable | Default | Notes |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://ollama:11434` | `/v1` is appended if missing |
| `OLLAMA_MODEL` | `hermes3:8b` | must support tools |
| `SPEACHES_BASE_URL` | `http://speaches:8000/v1` | |
| `STT_MODEL` | `Systran/faster-whisper-small` | |
| `TTS_MODEL` | `speaches-ai/Kokoro-82M-v1.0-ONNX` | |
| `TTS_VOICE` | `af_heart` | |
| `VAULT_DIR` | `/vault` | |
| `VAULT_WRITE_SUBDIR` | `AI Inbox` | the only folder writes may touch |
| `VAULT_READ_ONLY` | `false` | `true` refuses all writes |
| `VOICE_PORT` | `7860` | listens on `0.0.0.0` |
| `ICE_SERVERS` | empty | JSON list of `{urls, username?, credential?}`; empty = host candidates only |
| `ICE_TRANSPORT_POLICY` | `all` | `relay` forces TURN-only; requires a `turn:` entry |
| `LOG_LEVEL` | `INFO` | |

Invalid `ICE_SERVERS`, or `relay` without a TURN entry, stops startup with an error.

Example (local coturn over TCP):

```
ICE_SERVERS=[{"urls":"turn:coturn:3478?transport=tcp","username":"u","credential":"p"}]
ICE_TRANSPORT_POLICY=relay
```

Notes: aiortc uses only the first STUN and first TURN entry; a `turn:` URL without
`?transport=` defaults to UDP. The same list is returned to the browser by `/start`.
No Google STUN is used on either side.

## Vault tools

`search_notes`, `read_note`, `list_notes` read any `.md` in the vault. `create_note` and
`append_to_note` only write under `VAULT_DIR/VAULT_WRITE_SUBDIR`. Paths must be relative,
`.md`, without `..`, and must resolve (after symlinks) inside the vault. Hidden folders
(`.obsidian`, ...) are skipped by search and list.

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
