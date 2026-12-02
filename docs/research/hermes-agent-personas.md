# Hermes Agent: personas, API, memory, cron, config, mobile

Accessed 2026-12-02. Target: `nousresearch/hermes-agent:v0.23.6` (GitHub release v0.23.6, published 2026-12-02T05:35:59Z). Doc claims below come from `website/docs/` at git tag `v0.23.6` unless stated. Items not confirmed from a primary source are marked UNVERIFIED.

## Summary

| # | Question | Answer | Status |
|---|----------|--------|--------|
| 1 | Personas from a vault dir | Multiple agents exist as profiles under `$HERMES_HOME/profiles/<name>/`. SOUL.md loads only from the profile's own home. No documented load-from-arbitrary-dir. | VERIFIED (limits); symlink behaviour UNVERIFIED |
| 2 | HTTP API | OpenAI-compatible API server on port 8642, bearer key required. Persona is chosen by port or `/p/<profile>/` prefix, not by a request field. | VERIFIED |
| 3 | Memory and skills | Per profile in `<home>/memories/` and `<home>/skills/`. `skills.external_dirs` can add read/write skill folders. Memory dir is not configurable. | VERIFIED; memory-dir override UNVERIFIED |
| 4 | Scheduler | Built-in cron. Output goes to `~/.hermes/cron/output/` or a chat target. | VERIFIED |
| 5 | Model config | 64,000-token minimum confirmed. Custom endpoint keys confirmed. Telegram disable key confirmed; WhatsApp-specific key UNVERIFIED. | VERIFIED / partly UNVERIFIED |
| 6 | Mobile apps | No official apps. Herald is now called Kyllene and connects to the Hermes dashboard. Hermex connects to the host with password or browser sign-in. | VERIFIED (3rd-party) |

## 1. Personas / agent roster

- A profile is a separate Hermes home with its own `config.yaml`, `.env`, `SOUL.md`, memories, sessions, skills, cron jobs and state DB. Profiles live in `~/.hermes/profiles/<name>/` (in the Docker image, the home is `/opt/data`, so `/opt/data/profiles/<name>/`; the `/opt/data` mapping is from the Docker page, the nesting is inferred, UNVERIFIED). Source: profiles.md, v0.23.6.
- "Bot roster" exists as Bot Mode: a Bot is a profile shown in a desktop-app roster. It is built into the desktop app, not a separate file format. Source: bot-mode.md, v0.23.6.
- Definition fields: no single `agent.md`. Identity is `SOUL.md` (plain markdown, system-prompt slot #1). Model, provider, tools and skills are set in the profile's `config.yaml`. Secrets go in the profile's `.env`. An optional `--description "<role>"` is set at create time for kanban routing. Sources: profiles.md, personality.md.
- Create: `hermes profile create <name>`, with `--clone`, `--clone-from <src>`, `--clone-all`, `--no-credentials`. Source: profiles.md.
- Arbitrary directory: NOT supported for SOUL.md. personality.md states "Hermes loads `SOUL.md` only from `HERMES_HOME`" and does not look in the working directory. Source: personality.md, v0.23.6.
- `HERMES_HOME` is the profile boundary; `hermes -p <name>` sets it. Pointing `HERMES_HOME` at `/vault/machine/agents/<name>/` would make that folder a profile home, but that holds the whole state (state.db, .env, sessions), and the docs warn SQLite WAL can corrupt on virtiofs/9p mounts. Source: profiles.md; Docker page. Whether this works with a synced vault is UNVERIFIED.
- Symlinks: only one mention found, about symlinked `skills/` and a symlinked source `.env`/`config.yaml` in profile copy/import (profile-commands.md line 440, profiles.md line 175). Symlinking `SOUL.md` into the vault is UNVERIFIED (not documented, not tested).
- Import from a directory: `hermes import-agent --sync` pulls skills and memories from external Claude Code / Codex / Cursor trees (`~/.claude`, `~/.codex`, `~/.cursor`). Not documented for arbitrary paths. Source: profiles.md (`--sync-imports`).
- Other persona mechanisms: `/personality [name]` session overlays and custom presets in config; AGENTS.md as project context. Source: personality.md.

## 2. API

- Yes. API server is OpenAI-compatible: `POST /v1/chat/completions`, `/v1/responses`, `/v1/runs`, `GET /v1/models`, `/api/sessions/*`, `/v1/skills`, `/v1/toolsets`. Source: api-server.md, v0.23.6.
- Enable: `API_SERVER_ENABLED=true` and `API_SERVER_KEY=<key>` in the profile `.env`; start with `hermes gateway`. Default bind `127.0.0.1:8642`. For other containers on the Docker network set `API_SERVER_HOST=0.0.0.0`. Docker run: `-p 8642:8642 ... gateway run`. Sources: api-server.md; user-guide/docker page.
- Auth: `Authorization: Bearer <API_SERVER_KEY>`. The key is required for every deployment. The Docker page gives a minimum of 8 characters. The agent runs with its full toolset including terminal, so treat the key as a shell credential. Source: api-server.md.
- Select persona, option A (one port per profile): put `API_SERVER_PORT` and `API_SERVER_KEY` in each profile's own `.env`, run `hermes -p <name> gateway`. `/v1/models` advertises the profile name as the model ID (`alice`, `bob`). Source: api-server.md "Multi-User Setup with Profiles".
- Select persona, option B (one listener): enable `gateway.multiplex_profiles`, then call `/p/<profile>/v1/chat/completions`. The routed profile's own `API_SERVER_KEY` is required; the default key is rejected on named prefixes. Source: api-server.md "Multi-profile routing"; multi-profile-gateways.md.
- Not a selector: the docs' examples always send `"model": "hermes-agent"`. Whether the `model` field routes to a profile is not documented. UNVERIFIED. Treat it as a label.
- A `system` message in the request is layered on top of the profile's own prompt, so a caller can add instructions but not replace SOUL.md. Source: api-server.md "System Prompt Handling".
- Useful headers: `X-Hermes-Session-Id` (continue a transcript), `X-Hermes-Session-Key` (stable memory scope), `Idempotency-Key`. Source: api-server.md.

## 3. Memory and skills

- Memory: `MEMORY.md` (2,200 chars) and `USER.md` in `<HERMES_HOME>/memories/`, injected as a frozen snapshot at session start. Per profile: `hermes -p work` reads `~/.hermes/profiles/work/memories/`. Sessions are in `state.db`, searched with `session_search`. Source: memory.md, v0.23.6.
- No config key to relocate `memories/` was found. UNVERIFIED that none exists. External memory providers (Honcho, Hindsight, Mem0 and others) are installed as plugins (`hermes plugins install <name>`). Source: memory.md; profiles.md.
- Skills: primary dir `<HERMES_HOME>/skills/`. `skills.external_dirs` in `config.yaml` adds other folders (supports `~` and `${VAR}`; missing paths skipped). Agent-created skills still land in `skills/` or `skills.create_dir`. External dirs are not write-protected, so the agent can patch or delete skills there. Source: hermes-agent.nousresearch.com/docs/user-guide/features/skills (live docs, read 2026-12-02; the v0.23.6 raw file hit a GitHub rate limit).
- So a vault folder such as `machine/agents/<name>/skills/` can be a skill source via `external_dirs`. Memory and SOUL.md cannot be pointed at the vault by documented config.
- Safety: never point two agent processes at one profile home (profiles.md caution).

## 4. Scheduled / autonomous tasks

- Built-in scheduler ("Cron Scheduling"): natural-language or cron schedules, one or more skills attached per job, optional no-agent script-only mode. Create with `hermes cron create "every 1h" "<prompt>" --skill <name>` or `/cron add`. Source: features/cron.md, v0.23.6.
- Cron jobs are per profile and are not copied by `--clone`/`--clone-all`. Source: profiles.md.
- Output: the `deliver` option. `local` saves to `~/.hermes/cron/output/` (default on CLI); `origin` returns to the creating chat (default on messaging); `telegram`, `telegram:<chat_id>` and similar target platforms. Per-job output dir is `cron/output/<job_id>/`. Source: features/cron.md "Delivery options".
- Writing results into a vault folder is not a documented delivery target. UNVERIFIED. A script-only job or the agent's file tools could write there.

## 5. Model config

- Minimum context: confirmed 64,000 tokens. "Hermes Agent requires at least 64,000 tokens of context... Smaller windows are rejected at startup." Source: integrations/providers.md, v0.23.6.
- OpenAI-compatible endpoint, `config.yaml` (source of truth; `LLM_MODEL` in `.env` is removed):

```yaml
model:
  default: <model-name>
  provider: custom
  base_url: https://<host>/v1
  api_key: <key>          # or key_env: MY_PROVIDER_API_KEY
  context_length: 64000   # optional override
```

- Direct OpenAI: put `OPENAI_API_KEY` in `.env`, provider `openai-api`, optional `OPENAI_BASE_URL` (honored only for that provider). Source: providers.md.
- Disable Telegram: set `platforms.telegram.enabled: false` in `config.yaml`; it overrides `TELEGRAM_BOT_TOKEN` left in `.env`. Without a token or `enabled: true`, the adapter has no credentials to start. Source: messaging/index.md "Disabling a platform whose credentials are still in `.env`".
- Disable WhatsApp: the bridge is switched on by `WHATSAPP_ENABLED=true` in `.env`. Leave it unset or `false`. The `platforms.<name>.enabled: false` rule is written for platforms generally; WhatsApp is not named in the examples, so `platforms.whatsapp.enabled: false` is UNVERIFIED. Source: messaging/whatsapp.md; messaging/index.md.
- The Telegram and WhatsApp adapters only run under `hermes gateway`; the API server is part of the same gateway process, so disable them via config, not by skipping the gateway.

## 6. Mobile apps

- No official Nous Research mobile app was found in the docs index. Docs list only the Termux (Android install) guide. Source: hermes-agent.nousresearch.com/docs/llms.txt.
- Herald (Android): renamed Kyllene ("Formerly Herald"), unofficial, not affiliated with Nous. Connects directly to the running `hermes dashboard` (no vendor server). Login is dashboard username and password, or browser sign-in on SSO/OIDC; Cloudflare Access service tokens supported. Needs Hermes 0.22.0 or newer, tested to 0.23.4. Exact URL field format and relay: not documented. UNVERIFIED. Source: github.com/Giton22/kyllene/wiki (secondary, no date).
- Hermex (iOS): third-party native iPhone/iPad client, version 2.2 (17 Nov), works with Hermes 0.23.1. Add your Hermes host as a server; sign in with password, browser, or a passwordless dashboard. Older Hermes Web UI servers still work as legacy. Exact fields not described. UNVERIFIED. Source: App Store id6767006319.
- Both target the dashboard (default port 9119, `HERMES_DASHBOARD=1`; a non-loopback bind needs basic auth, OAuth or OIDC or it fails closed). They do not use the API server key. Source: Docker page.
- Android alternatives seen on F-Droid: Ares (formerly Hermes Android) 4.0.19, 2026-11-30, over LAN, Tailscale or HTTPS with dashboard sign-in. Source: f-droid.org/packages/com.hermesagent.hermes_android/.

## Contradictions to the assumption "persona definitions can live in the vault and Hermes can load them"

- SOUL.md loads only from `HERMES_HOME`, not from an arbitrary path.
- A persona is a whole profile directory (config, .env, state.db, memories, skills), not a single `agent.md`. There is no documented name/prompt/tools/model frontmatter file.
- Only skills have a documented external path (`skills.external_dirs`).
- Fallback that stays inside documented behaviour: a sync step that copies vault `agent.md` content into `<profile>/SOUL.md` and writes `config.yaml` fields, with the vault as source of truth. Symlinks and a vault-mounted `HERMES_HOME` are UNVERIFIED.

## Sources

- Release v0.23.6: https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.6
- Raw docs at tag v0.23.6 (`https://raw.githubusercontent.com/NousResearch/hermes-agent/v0.23.6/website/docs/<path>`): `user-guide/profiles.md`, `user-guide/bot-mode.md`, `user-guide/features/api-server.md`, `user-guide/features/personality.md`, `user-guide/features/memory.md`, `user-guide/features/cron.md`, `user-guide/multi-profile-gateways.md`, `user-guide/configuration.md`, `user-guide/messaging/index.md`, `user-guide/messaging/telegram.md`, `user-guide/messaging/whatsapp.md`, `integrations/providers.md`, `reference/profile-commands.md`
- Docker: https://hermes-agent.nousresearch.com/docs/user-guide/docker
- Skills: https://hermes-agent.nousresearch.com/docs/user-guide/features/skills
- Docs index: https://hermes-agent.nousresearch.com/docs/llms.txt
- Kyllene (formerly Herald): https://github.com/Giton22/kyllene/wiki
- Hermex: https://apps.apple.com/app/id6767006319
- Ares: https://f-droid.org/packages/com.hermesagent.hermes_android/
