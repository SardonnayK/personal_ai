# personal_ai

A self-hosted personal AI assistant that runs on your own machine. You talk to one orchestrator agent, Sol, by voice or on a chat page. Sol answers from your Obsidian vault and hands longer jobs to subagents (scribe, scout, kit). The agents are plain markdown files in your vault, so you edit them like any other note.

Everything runs in Docker with one local model (`qwen3:8b`). Nothing needs an internet connection after setup, except the chat page's browser assets (see [chat page](#chat-page)).

## prerequisites

Target machine: Windows, Docker Desktop on WSL2, RTX 2080 Super (8 GB), 32 GB RAM.

- Docker Desktop with WSL2 and GPU support. Run the commands below from a WSL shell where `docker compose` works.
- A current NVIDIA driver on Windows. `setup.sh` fails with a clear message if the GPU is not visible inside the containers.
- `curl` and `openssl` in your WSL shell (the setup scripts call both).
- An existing, empty folder for the vault on C:, for example `C:\Users\<you>\<vault>`. In WSL that is `/mnt/c/Users/<you>/<vault>`. The stack never creates the vault folder.
- Optional: `uv` (only for `--webrtc-test`), `jq` (only for `scripts/check-workflows.sh`).
- Internet during setup, to pull the model (`qwen3:8b`, about 5 GB) and the speech models.

## quickstart

```bash
git clone <repo-url> personal_ai
cd personal_ai
git checkout feat/orchestrator-stack
cp .env.example .env
```

Open `.env` and set `VAULT_PATH` to your vault folder as a WSL path:

```
VAULT_PATH=/mnt/c/Users/<you>/<vault>
```

Check `TZ` while you are there. It defaults to `Africa/Johannesburg` and sets the dates in your daily notes. A `TZ` exported in your shell overrides `.env`.

Then run:

```bash
./scripts/setup.sh
./scripts/doctor.sh
```

On a clean install this took about 22 minutes, mostly the `qwen3:8b` pull plus the speech models.

`setup.sh` runs these steps in order and stops at the first failure: `setup-vault.sh`, `setup-ollama.sh`, `setup-speaches.sh`, `setup-vault-svc.sh`, `setup-n8n.sh`, `setup-voice.sh`. Each one starts what it needs, generates the secrets it owns into `.env`, and checks its own result.

- **Safe to re-run.** Setup is idempotent and never overwrites an existing value. Fix the error it prints and run it again.
- **Optional WebRTC check.** `./scripts/setup.sh --webrtc-test` also runs a real WebRTC handshake through coturn. It needs `uv`.
- **Protect `.env`.** It holds every secret. Back it up. Never delete or regenerate `N8N_ENCRYPTION_KEY`: n8n credentials stored with the old key become unrecoverable.

When setup finishes it prints the three URLs:

| What | URL |
|---|---|
| voice | `http://localhost:7860/client/` |
| chat page | `http://localhost:5678/webhook/orchestrator-chat/chat` |
| n8n UI | `http://localhost:5678` |

The n8n owner login is `N8N_OWNER_EMAIL` and `N8N_OWNER_PASSWORD` in `.env`. Setup generates both if you leave them empty.

### voice

Open `http://localhost:7860/client/` and allow the microphone. The microphone needs `localhost` or HTTPS. One voice session can be live at a time.

### chat page

1. Sign in to the n8n UI at `http://localhost:5678` with `N8N_OWNER_EMAIL` and `N8N_OWNER_PASSWORD` from `.env`.
2. In the same browser, open `http://localhost:5678/webhook/orchestrator-chat/chat`.

If you are not signed in, the page redirects into n8n's sign-in flow, which may show a consent screen. Approve it.

- **Dedicated browser profile.** Open the chat page in a browser profile that visits nothing else. The session cookie is `SameSite=Strict`, but other localhost ports still count as the same site.
- **Internet in the browser.** The page loads its JavaScript and CSS from `cdn.jsdelivr.net`, so your browser needs internet. n8n itself does not.
- **Not yet verified in a browser.** Only the authenticated API path of the chat page has been tested. The full page load in a browser has not. If the page does not load, open the `orchestrator` workflow in the n8n editor and use its built-in chat panel. It talks to the same workflow.

Voice and chat share one memory. Both log every turn to Sol's conversation log, so Sol knows what you said on either one.

## first things to try

1. **Delegate by voice.** Say "ask scout what's in my inbox". You hear "On it". Sol keeps talking with you while scout works.
2. **Find the job line.** A line for the job lands in `personal/daily/<today>.md`. Open it in Obsidian.
3. **Hear the result.** Sol raises the result when the conversation naturally touches it, or at the next pause. The pause is `LULL_SECONDS` of quiet after Sol stops speaking (default 6). Results that no one has heard stay queued, and the next session, on voice or chat, raises them at its first pause.
4. **Repeat on the chat page.** Type the same request. The chat page uses the same Sol, memory and subagents.
5. **Try an edit with confirmation.** Ask Sol to add a line to a note you wrote. Sol reads out the exact change ("Append N chars to <path>: ...?"). Only your very next reply can confirm it. "yes" or "ok" works. Anything else cancels it.
6. **Let a subagent edit a note.** Name the note in your request and a subagent may edit it. Use the full path or a `[[link]]`. A bare file name works only if it is unique in `personal/` and at least 4 characters long (without `.md`). Anything you did not name becomes a suggestion note in `personal/inbox/` instead.
7. **Capture without the model.** The `capture-note` webhook writes a note straight to the inbox:

   ```bash
   curl -X POST http://localhost:5678/webhook/capture-note \
     -H 'X-Capture-Token: <N8N_CAPTURE_TOKEN from .env>' \
     -H 'Content-Type: application/json' \
     -d '{"title":"Hello","body":"First note"}'
   ```

## first-run checks on your machine

Nothing has run on the 8 GB target yet. The model scored well in a spike, but all speed numbers came from a 4 GB dev box and do not apply to your GPU. Please check these and note the results.

1. **How quickly voice replies feel.** Have a short conversation. The design target is under 1 second from the end of your speech to the first audio (RAID item U14), and it is unmeasured on your GPU.
2. **GPU memory with everything loaded.** Talk to Sol first so the model and Speaches are both resident, then run `nvidia-smi` on Windows or in WSL. `./scripts/doctor.sh` reads the same figure. It prints PASS when at least 500 MiB is free and WARN below that. Expect PASS or WARN on the 8 GB card. WARN means slowdowns or model reloads are likely, not that the stack is broken.
3. **If voice is slow.** Confirm the model runs fully on the GPU:

   ```bash
   docker compose exec ollama ollama ps
   ```

   The `PROCESSOR` column should read `100% GPU`. A CPU/GPU split means layers are offloaded to the CPU, which is what made the 4 GB box slow (`qwen3:8b` showed 64% CPU / 36% GPU there).
4. **Run `./scripts/doctor.sh` after a chat.** Its model check shows WARN until the model has been used once.

Do not switch to `qwen3:4b` as a fix. In the spike it wrote its reasoning into the reply and took a median of 85 s per turn. If you change `LOCAL_MODEL` in `.env`, re-run `./scripts/setup.sh`: it pulls the new model and renders its name into the n8n workflows. See `docs/research/spike-local-model.md`.

Avoid heavy local subagent jobs during a voice call. Voice and subagents share one model slot (RAID item R6).

### what doctor.sh checks

`./scripts/doctor.sh` prints PASS, WARN or FAIL per check and changes nothing. It exits 1 if any check fails. WARN does not fail it. Run it with the stack up.

- vault-svc validates every agent definition.
- Only vault-svc mounts the vault (three zone mounts, no other container).
- Ollama has exactly one model loaded, at context 8192.
- VRAM headroom (above).
- Every endpoint refuses a missing or wrong token: the three n8n webhooks, voice `/internal/jobs`, and vault-svc.
- n8n has no route to the internet.
- Published ports bind loopback only.
- Ollama and Speaches are unreachable from the host.
- `TZ` matches across containers.
- The six tokens are at least 32 characters and distinct.

## how it fits together

Interfaces and agents are separate. Voice and the chat page are interfaces. Sol, scribe, scout and kit are agents, defined in the vault.

```
 you ── voice ──> voice-agent ──┐
                  (Pipecat, STT/TTS via Speaches)
                                ├─ delegate ─> n8n: run-subagent ──> subagent (scribe/scout/kit)
 you ── chat ───> n8n: orchestrator ┘                                     │
                  (hosted chat page)                                      │
                                                                          ▼
 Ollama (qwen3:8b) <── voice-agent, n8n            vault-svc  <── every note read and write
                                                      │
                                                      ▼
                                             your vault (personal/ project/ machine/)
```

### the agents

| Agent | Role | Does |
|---|---|---|
| `sol` | orchestrator | Talks with you on every interface. Does quick lookups and captures. Delegates the rest. |
| `scribe` | writer | Captures, summaries, digests, wrap-ups. |
| `scout` | reader | Answers questions from your notes and cites paths. Cannot write. |
| `kit` | writer | Project and engineering notes. Writes reusable patterns to `project/_patterns/` with no client details. |

`kit` is hinted `cloud`. With no cloud provider configured, any `cloud` or `auto` route falls back to local, so all four agents run on `qwen3:8b` today.

### vault-svc is the only process that touches the vault

Only the `vault-svc` container mounts your vault, and only the three zone folders, never the vault root or `.obsidian/`. Voice-agent and n8n reach notes through its HTTP API, with separate tokens. vault-svc enforces the write rules in code, assembles Sol's prompt, keeps the conversation log, and holds the queue of results you have not heard yet. That queue survives a restart or hang-up.

### the n8n workflows

n8n has no route to the internet. It reaches Ollama, vault-svc and voice-agent over internal Docker networks. A small `socat` container, `n8n-proxy`, publishes the one n8n port. Setup imports and publishes these from `n8n/workflows/`:

| Workflow | Endpoint | Purpose |
|---|---|---|
| `orchestrator` | `/webhook/orchestrator` (token), `/webhook/orchestrator-chat/chat` (sign-in) | Sol for text: the API and the hosted chat page. |
| `run-subagent` | `/webhook/run-subagent` (token) | Runs one subagent job and files its result. Voice-agent calls it. |
| `capture-note` | `/webhook/capture-note` (token) | Writes a note to the inbox. |

`n8n/templates/` holds Telegram workflows. Setup never imports them.

### the vault

```
<vault>/
  personal/   inbox/  daily/  meetings/  retros/      your notes
  project/    _patterns/  <project>/                   work notes, one folder per project
  machine/    shared/  agents/<name>/                  agent-owned
```

Each `machine/agents/<name>/` holds `agent.md` (the definition, yours), `index.md`, `memory.md` and `journal/`. Sol's folder also holds `log/`, the conversation log. Full rules are in `config/vault-rules/AGENTS.md`.

The write policy in brief:

- **`personal/`.** Agents read everything. They append to `daily/` and create new notes in `inbox/`. They change a note you wrote only when your own request names it, and Sol asks you to confirm first. Anything else becomes a suggestion note in `inbox/`.
- **`project/`.** Agents read and create. Changing an existing note needs your request, as in `personal/`. Reusable patterns go straight to `project/_patterns/`.
- **`machine/`.** Each agent writes its own folder. No agent writes `agent.md` or `memory.md`.
- **Never.** Agents do not delete or rename notes.

Create projects with `./scripts/project.sh new <name>`. The name is lowercase kebab-case, for example `client-portal`.

Obsidian can overwrite an agent's append to a note that is open with unsaved changes. Save or close a note before asking an agent to change it.

## adding or editing an agent

Agents live in your vault at `machine/agents/<name>/agent.md`, not in the repo. `config/agents-seed/` is only the starting copy. `setup-vault.sh` copies a seed file only when it is missing, so editing the seed never changes an existing vault.

1. Edit `machine/agents/<name>/agent.md` in Obsidian. For a new agent, create `machine/agents/<name>/` with an `agent.md` and an `index.md`. The folder name is the agent's `name` (lowercase kebab-case, 2 to 32 characters).
2. Bump `version` in the frontmatter on every edit.
3. Validate:

   ```bash
   docker compose exec vault-svc python -m vault_svc validate
   ```

   It prints each error and warning, then `N valid agent(s): ...` and `OK` or `FAILED`. Invalid definitions are skipped, never half-loaded. An invalid orchestrator makes `/health` report `degraded`.

vault-svc caches by file time, so a valid edit applies on the next turn on every interface. The frontmatter fields (`role`, `model_hint`, `tool_profile`, `schedules`) and size limits are in `docs/contracts/agent-v1.md`. Subagents take `model_hint` of `local`, `cloud` or `auto`, and a `tool_profile` of `reader` or `writer`.

## day-to-day commands

Run these from the repo root. Plain `docker compose up -d` starts only Ollama and vault-svc. The voice and n8n services sit behind the `voice` and `automation` profiles, so name both.

| Task | Command |
|---|---|
| Start or update everything | `./scripts/setup.sh` (safe any time) |
| Start without re-running setup | `docker compose --profile voice --profile automation up -d` |
| Status | `docker compose --profile voice --profile automation ps` |
| Stop (keeps data) | `docker compose --profile voice --profile automation stop` |
| Health and security check | `./scripts/doctor.sh` |
| Validate agents | `docker compose exec vault-svc python -m vault_svc validate` |
| Follow logs | `docker compose logs -f voice-agent` (also `vault-svc`, `n8n`, `ollama`, `speaches`, `coturn`) |
| Loaded model and GPU split | `docker compose exec ollama ollama ps` |
| List or add a project | `./scripts/project.sh list`, `./scripts/project.sh new <name>` |
| Check the n8n workflows against the tool profiles | `./scripts/check-workflows.sh` (needs `jq`) |
| WebRTC handshake check | `./scripts/setup.sh --webrtc-test` (needs `uv`) |

Containers use `restart: unless-stopped`, so they come back when Docker Desktop starts. After `git pull`, run `./scripts/setup.sh` to rebuild and re-import the workflows.

Do not run `docker compose down -v`. It deletes the named volumes: the downloaded models, n8n's data and vault-svc's pending-results queue.

### reaching Ollama and Speaches for debugging

Ollama and Speaches publish no host port because they have no authentication. To reach them from the host, add the debug override:

```bash
docker compose --profile voice -f docker-compose.yml -f docker-compose.debug.yml up -d ollama speaches
```

Ollama is then on `127.0.0.1:11434` and Speaches on `127.0.0.1:8000` (`OLLAMA_PORT` and `SPEACHES_PORT` change them). `doctor.sh` FAILs while they are published. Undo it with `docker compose --profile voice --profile automation up -d`.

## troubleshooting

| Symptom | Fix |
|---|---|
| Setup stops with an error | Read the message, fix it, run `./scripts/setup.sh` again. |
| `VAULT_PATH ... does not exist` | Create the empty folder first, then set `VAULT_PATH` as a WSL path (`/mnt/c/...`). |
| `TitleCase folders found` | An older vault tree has `Personal`, `Project` or `Machine`. Rename them (and their subfolders) to lowercase by hand, using the two-step `mv` that the message prints. |
| `nvidia-smi failed inside the ollama container` | Check the NVIDIA driver and Docker Desktop's WSL2 GPU support, then `docker compose up -d --force-recreate ollama`. The same message exists for `speaches` with `--profile voice`. |
| `Model is not reported on GPU` | Ollama fell back to CPU. See `docker compose logs ollama`. |
| `vault is not writable by uid 10001` | Native Linux only. vault-svc runs as uid 10001: `sudo chown -R 10001 "$VAULT_PATH"` or `sudo setfacl -R -m u:10001:rwX "$VAULT_PATH"`. On a Windows path (`/mnt/c/...`) no extra step was needed. |
| `BIND_ADDR=0.0.0.0` refused | Intended. Use `127.0.0.1`, or a specific Tailscale IP (see [tailscale](#tailscale-optional)). |
| No audio | Run `./scripts/setup.sh --webrtc-test`, then `docker compose logs coturn voice-agent`. Media relays through coturn on TCP port 3478. |
| Voice page says a session is already live (409) | Only one session at a time. Close the other voice tab. |
| Chat page redirects to a sign-in page | Sign in to the n8n UI first, in the same browser. |
| Chat page is blank | Check that the browser has internet (assets come from `cdn.jsdelivr.net`), or use the workflow's chat panel in the n8n editor. |
| Sol returns an empty reply or repeats an earlier line instead of acting | A known quirk of the local 8B model. Ask again. |
| `doctor.sh` WARN: no loaded model | The model loads on first use. Talk to Sol, then re-run. |
| `doctor.sh` FAIL: ports reachable from the host | The debug override is still applied. Remove it as above. |
| Dates or times in notes are off | Set `TZ` in `.env`, check that your shell does not export `TZ`, then re-run `./scripts/setup.sh`. |

## tailscale (optional)

Skip this for local use. Voice and the chat page work on `localhost` without it. Remote access is documented here but has not been run. Read `docs/adr/0021-tailscale-documentation-only.md` and `docs/adr/0003-webrtc-coturn-tcp-relay.md` first.

**Rules that stay fixed:**

- `setup.sh` refuses `BIND_ADDR=0.0.0.0`. The only alternatives are `127.0.0.1` and one specific Tailscale IP.
- Ollama and Speaches stay unpublished. They have no authentication.
- `BIND_ADDR` moves every published port at once: voice, n8n and coturn. Without the settings below, the voice page and n8n are open to anyone on your tailnet.

**What to set in `.env` when `BIND_ADDR` is a Tailscale IP:**

```
BIND_ADDR=<your tailscale ip>
VOICE_AUTH_USER=<user>
VOICE_AUTH_PASSWORD=<password>
VOICE_ALLOWED_ORIGINS=https://<box>.<tailnet>.ts.net
VOICE_ALLOWED_HOSTS=<box>.<tailnet>.ts.net
```

Set `VOICE_AUTH_USER` and `VOICE_AUTH_PASSWORD` together. The two `ALLOWED` lists are comma-separated and add to `localhost`. The format is in `services/voice-agent/README.md`. Then re-run `./scripts/setup.sh`.

**What this does not solve.** ADR-021 prefers Tailscale Serve over changing `BIND_ADDR`, and lists what breaks when you leave loopback:

- Browsers need HTTPS for the microphone, so voice needs a TLS front such as Tailscale Serve.
- coturn runs without TLS and the voice client's ICE list points at `turn.localhost`. Remote voice needs a browser-facing ICE list. The TURN credentials are handed to the browser by the voice page's `/start` call.
- n8n needs HTTPS, or `N8N_SECURE_COOKIE=false`, for sign-in over HTTP.
- `orchestrator.json` allows chat page origins `http://localhost:5678` and `http://127.0.0.1:5678` only, and `WEBHOOK_URL` is `http://localhost:5678/` in `docker-compose.yml`. Expect to change both for a remote chat page.
- Tailscale Serve TCP forwarding on Windows is unverified (RAID item A8).

`doctor.sh` reports WARN, not FAIL, for ports bound to a non-loopback `BIND_ADDR`.

## deferred and known limits

**Known limits of the local model.** The 8B model sometimes returns an empty reply, or repeats an earlier line instead of acting. Retry. Tool calling scored 29/30 for `qwen3:8b` in the spike, against 20 to 21 of 30 for `hermes3:8b`, the model the original brief named. Latency on your GPU is unmeasured.

**Not built, or built but not live:**

| Item | State |
|---|---|
| Telegram | Templates only, in `n8n/templates/`. Needs a bot token and is not imported by setup. |
| Cloud models | Built, untested (no credentials). `kit`'s `cloud` route and every `auto` route fall back to local. |
| Egress proxy (squid) | Deferred. Nothing needs the internet, so n8n stays offline. |
| Scheduled jobs | Deferred. Scribe's two seed schedules (07:00 inbox digest, 21:00 wrap-up) do not run. |
| Nightly memory consolidation | Deferred. `memory.md` stays at its seeded stub. Your "remember" lines are kept in Sol's conversation log. |
| Meaning-based search | Not built. Search is keyword-only (`SEARCH_BACKEND=keyword`). The backend seam is ready for an embedding backend. |
| WhatsApp | Deferred. |

Voice transcripts are stored as plain text in `machine/agents/sol/log/` in your vault (RAID item R31).

## where to read more

- `docs/adr/` has one decision record per file. Start with `docs/adr/README.md`, which lists status and what supersedes what.
- `docs/raid.md` is the risks, assumptions, issues and dependencies log. Items R37, U13 and U14 are the ones your first-run checks answer.
- `docs/contracts/agent-v1.md` defines the agent file format, tools, write grants and prompt budgets. `docs/contracts/run-subagent.md` and `docs/contracts/vault-svc.openapi.yaml` cover the job and API shapes.
- `docs/research/spike-local-model.md` has the model comparison and what is and is not valid on the dev box.
- `services/voice-agent/README.md` documents the voice environment variables and behavior.
- `config/vault-rules/AGENTS.md` has the full vault rules.
- `.env.example` documents every setting.
