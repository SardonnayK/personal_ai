# RAID log

Risks, assumptions, issues and dependencies for the personal AI assistant stack.

- **Owner:** `owner` is the person who runs the stack. `build` is the build effort (the agents and scripts that implement it).
- **Status:** `open`, `mitigated` or `retired`. Retired items stay, with the reason.
- **Sources, in precedence order:** v1 design (R1 to R15, A1 to A8, I1 to I5, D1 to D6), v2 RAID delta (R16 to R26, A9 to A11, I6, D7), v3 RAID delta and section 12 (R27 to R36, A12, U1 to U15, I7, D8, D9), then the owner decisions D1 to D9. Decision records are in `docs/adr/`.
- **IDs:** v2 skipped R19, so there is no R19. The v1 item R15 became R15' in v2. Both are carried here as R15.
- **Owner decisions referenced:** D1 drops Hermes and DSH. D7 says there are no Telegram or cloud credentials yet. D9 sets the prototype scope and defers squid, Telegram, the scheduler and WP0b-target.
- **Reading "D1" to "D9":** in the Dependencies table the ID column is a RAID item. Everywhere else in this file, a bare "D1" to "D9" in text means an owner decision.

## Risks

| ID | Description | Owner | Status | Mitigation |
|---|---|---|---|---|
| R1 | Private overmount bypassed through a case or 8.3 alias on the Windows share. | build | retired | Retired in v2: the owner dropped the hidden Private folder ([ADR-027](adr/0027-one-knowledge-base-for-all-heads.md)). The mask and probe are removed. |
| R2 | Trusted mode lets Hermes or DSH rewrite or delete Personal notes. | owner | retired | Retired in v2, replaced by R20. Hermes and DSH are also dropped (D1). |
| R3 | Unapproved `_Proposed` drafts readable by all heads, so cross-project content reaches the cloud. | owner | retired | Retired in v2: the Project zone has no IP guard because the owner owns all projects ([ADR-029](adr/0029-patterns-direct-to-project-patterns.md)). |
| R4 | `Machine` is a read-write channel shared across projects and visible to the cloud head. | owner | retired | Retired in v2: sharing is now intended ([ADR-027](adr/0027-one-knowledge-base-for-all-heads.md)). |
| R5 | DSH prompts exceed 8k, so Ollama truncates silently. | build | retired | Retired by D1: DSH is dropped. The same overflow risk for voice is R21. |
| R6 | Voice reply latency while other callers share Ollama's single slot (text orchestrator, local subagents). | owner | open | `auto` subagents go to cloud while voice is live. Local subagent steps interleave per request. Do not run heavy local jobs during a call. `NUM_PARALLEL=2` only if WP0b-target shows it fits ([ADR-042](adr/0042-gpu-one-resident-local-model.md)). Changed in v2 and v3; see R29. |
| R7 | VRAM headroom is thin (about 0.4 to 1.1 GiB), and desktop apps can tip it into system-RAM spill. | build | open | `doctor.sh` prints an `nvidia-smi` snapshot. No embedding model is loaded. Measured in WP0b-target (see R37). |
| R8 | Hermes default-plugin or lazy installs fail without egress. | build | retired | Retired by D1: Hermes is dropped. |
| R9 | DSH preview release has breaking changes. | build | retired | Retired by D1: DSH is dropped. |
| R10 | Domain fronting through a CDN-fronted provider can tunnel to other sites on the same CDN. | build | open | Accepted. Applies only when the egress proxy exists, which D9 defers. ssl-bump only if needed. |
| R11 | Obsidian overwrites an agent append to a note that is open and unsaved. | owner | open | Captures go to new inbox files. Documented. See also R17. |
| R12 | Telegram replies and captures can leave the machine, and replies can carry vault content through Telegram's cloud (by design since v2). | owner | open | The owner should explicitly accept this before Telegram is enabled. Telegram is deferred and has no credentials (D7, D9). |
| R13 | voice-agent sits on `agent_net`, which has egress, and holds vault text in its context. | build | open | Since v3 it has no vault mount and reaches the vault only through vault-svc. Later option: an internal `voice_net`. |
| R14 | A hand-edit of `.env` sets a reserved or invalid project name. | build | retired | Retired in v2: the active-project concept is gone ([ADR-012](adr/0012-active-project.md)). |
| R15 | The LLM context cannot be reset on a project or persona switch through the Pipecat API. | build | retired | Retired in v3: there is no project or persona switching ([ADR-035](adr/0035-one-orchestrator-two-instances.md)). |
| R16 | Hermes or DSH edits a persona's `agent.md`, because the restriction was instruction-only. | owner | retired | Retired in v3 (lowered to LOW first): vault-svc refuses every LLM-tool write to `agent.md`, `memory.md` and `log/` on every path ([ADR-036](adr/0036-agent-1-definition-contract.md)). Hermes and DSH are also dropped (D1). |
| R17 | Lost update when two writers append to the same file, or when Obsidian holds an unsaved buffer. | owner | open | Within the stack there is one writer (vault-svc lock). Only Obsidian remains concurrent. Append-only lines at end of file. Accepted. |
| R18 | The whole vault can go to a cloud provider (cloud subagents, the cloud orchestrator, consolidation). | owner | open | Accepted by the owner ([ADR-027](adr/0027-one-knowledge-base-for-all-heads.md)). Until a cloud provider is configured every route is local ([ADR-049](adr/0049-four-seed-agents-and-cloud-fallback.md)). |
| R20 | A prompt injection in a note drives an autonomous agent into destructive edits. | build | open | Subagents have no delete tools. Edits to existing human notes need a scoped grant tied to a user turn, limited to the named paths with a 30-minute TTL ([ADR-047](adr/0047-scoped-write-grants.md)); everything else is a suggestion note. File Recovery plus a host backup. Review scheduled tasks. Changed by D2. |
| R21 | The voice prompt overflows 8k, so Ollama truncates silently. | build | open | Prompt parts are capped in code. A message-window trimmer keeps context under 7,600 tokens. Budget tests in vault-svc and voice-agent. |
| R22 | The multiplexed Hermes gateway (H7) does not run cron for all profiles. | build | retired | Retired in v3, and moot after D1: Hermes is dropped. |
| R23 | `USER.md` diverges between personas. | owner | retired | Retired in v3: one shared `machine/shared/user.md`, written only by consolidate ([ADR-037](adr/0037-memory-log-consolidated-memory-shared-user.md)). |
| R24 | A single point of failure: vault-svc and n8n. | build | open | vault-svc is core-tier and light, with a restart policy. Without n8n, voice can still chat but cannot delegate. `/note` style captures do not need the LLM. |
| R25 | A TitleCase scaffold from an earlier version already exists on disk. | build | mitigated | `setup-vault.sh` has a case guard that stops and prints a two-step rename hint (commit 8e858b5, [ADR-030](adr/0030-lowercase-naming-and-case-guard.md)). The owner still renames by hand if it triggers. |
| R26 | Runaway cloud cost from scheduled jobs or long agent loops. | owner | open | Set a spend cap in the provider console. Few schedules. No cloud provider exists yet (D7). |
| R27 | The local model emits tool calls as text, or picks the wrong tool (U1). | build | open | WP0a pass bar of 27 of 30 with at most 1 text leak. At most 6 tools per profile. Cloud per definition as fallback (not testable without credentials). |
| R28 | VRAM thrash from a second model, or a `num_ctx` or `keep_alive` mismatch (U4). | build | open | `OLLAMA_MAX_LOADED_MODELS=1`. Parity rule of 8192 and 30m on every client. `check-workflows.sh`. `doctor.sh` checks `ollama ps` ([ADR-042](adr/0042-gpu-one-resident-local-model.md)). |
| R29 | Voice stalls while a `local` subagent runs. | build | open | `auto` spills to cloud when available. Per-step interleave. `NUM_PARALLEL=2` if WP0b-target shows it fits. |
| R30 | An async result is lost (hang-up, failed callback). | build | mitigated | D8: results are stored in a durable pending queue in vault-svc and raised at the first lull of the next session on any head. Also logged to the daily note and the log ([ADR-051](adr/0051-voice-pending-results-delivery.md)). The v3 Telegram fallback no longer exists. |
| R31 | Full voice transcripts are stored in plain text in the vault log. | owner | open | Accepted. Daily files. A prune policy comes later. |
| R32 | Caller impersonation or `/turns` spoofing used to defeat the confirm rule. | build | open | Fixed headers on the canvas, not from `$fromAI`. Per-client tokens and scopes. Only orchestrator instances post `role:user`. Sentinel review. |
| R33 | Relay heads double the cost and latency per turn. | owner | retired | Retired by D1: Hermes and DSH relay heads are dropped. |
| R34 | The n8n canvas drifts from `config/tool-profiles.json`. | build | open | `scripts/check-workflows.sh`, run by `doctor.sh`. |
| R35 | The n8n cloud chat model ignores `HTTPS_PROXY` (U11). | build | open | WP7 check. `CLOUD_ENABLED=false` makes `auto` mean local. Moot until the proxy and cloud credentials exist (D7, D9). |
| R36 | n8n execution data retains vault content. | build | open | `EXECUTIONS_DATA_PRUNE=true` with a 7-day maximum age (`EXECUTIONS_DATA_MAX_AGE=168`). |
| R37 | Nothing has run on the target machine yet (Windows, Docker Desktop on WSL2, RTX 2080 Super 8 GB). Development ran on a smaller dev box, so VRAM fit, latency and 8B behaviour are estimates. | owner | open | WP0b-target: the owner runs the voice latency and VRAM test on the target (D9). It gates the final `.env` values (`LOCAL_MODEL`, `NUM_PARALLEL`). Related to U13 and U14. |

## Assumptions

| ID | Description | Owner | Status | Validation |
|---|---|---|---|---|
| A1 | Non-root container uids can write to the Windows bind (seen for 1000 and 10001). | build | open | Confirm that vault-svc (uid 10001) can write the vault on first run. The v1 check for Hermes uid 10000 no longer applies. |
| A2 | Compose interpolates boolean `read_only:` like `internal:`. | build | retired | Retired in v2: no longer used. |
| A3 | Hermes honours `HTTPS_PROXY` and the custom-provider keys. | build | retired | Retired by D1: Hermes is dropped. |
| A4 | DSH CLI flags still hold at 0.2.2-rc.5, and the web profile loads skill-filesystem. | build | retired | Retired by D1: DSH is dropped. |
| A5 | Node 24 `NODE_USE_ENV_PROXY=1` works for DSH cloud mode. | build | retired | Retired by D1: DSH is dropped. |
| A6 | Squid tolerates wrapper-generated never-matching allow files. | build | open | Deferred with the egress proxy (D9). Validate when squid is built. |
| A7 | Container writes trigger an Obsidian refresh on Windows. | owner | open | Observe during the first run. Writes now come from vault-svc. |
| A8 | Tailscale Serve on Windows supports TCP forwarding. | owner | open | Check when adopting Tailscale (optional). The mobile path is the n8n chat page over Tailscale (D1). |
| A9 | The Hermes assumptions H1 to H16 hold. | build | retired | Retired in v3 except U6 and U7, which D1 then retired. |
| A10 | Pipecat supports `set_messages`, `set_tools` and a TTS voice change mid-session. | build | retired | Retired in v3: no persona switching. |
| A11 | Symlinks inside the Hermes volume that point into the Windows bind survive restarts. | build | retired | Retired in v3: no symlinks. |
| A12 | The v3 unverified assumptions U1 to U15 hold. | build | retired | Retired as a bundle: each item is tracked separately as U1 to U15 below. |
| U1 | The local model calls tools reliably on the n8n path and on the Ollama `/v1` path that Pipecat uses. | build | open | WP0a spike (`n8n/spike/`, `scripts/spike/`). Fallback: cloud per definition, or fewer tools. |
| U2 | The Ollama model field in an n8n agent node accepts an expression. | build | retired | Not needed: [ADR-038](adr/0038-n8n-runner-orchestrator-and-run-subagent.md) uses fixed nodes behind a Switch. |
| U3 | A system message supplied by expression works end to end (the owner reports it verified). | build | open | Verify in WP7. Fallback: put the instructions at the start of the Prompt. |
| U4 | The n8n Ollama node's `num_ctx` and `keep_alive` behaviour causes no model reload. | build | open | WP0b-target and WP7. Set 8192 and 30m explicitly. `doctor.sh` checks `ollama ps`. |
| U5 | qwen3 thinking can be switched off through n8n. | build | open | WP0a. Fallback: `/no_think` plus stripping `<think>` blocks. |
| U6 | MCP Trigger plus Workflow Tool parameters reach Hermes (n8n issue #15320). | build | retired | Retired by D1: the Hermes MCP path is removed. |
| U7 | Hermes toolsets can be limited to MCP only, and the MCP timeout tolerates long runs. | build | retired | Retired by D1: Hermes is dropped. |
| U8 | DSH has an MCP client. | build | retired | Retired by D1: DSH is dropped. |
| U9 | Pipecat `run_llm=False` plus `TTSSpeakFrame`, and idle injection plus `LLMRunFrame`, work as needed. | build | open | WP0b-dev. Fallback: the LLM says "on it", and results are included with the next user turn. D8 keeps the lull injection step. |
| U10 | An n8n webhook set to respond "Immediately" keeps executing after it responds. | build | open | Verify in WP7. Fallback: a Respond to Webhook node first. |
| U11 | The n8n cloud chat model goes through squid via `HTTPS_PROXY`. | build | open | Verify in WP7 once squid and cloud credentials exist (D7, D9). Fallback: `CLOUD_ENABLED=false`. Untested, needs credentials. |
| U12 | An HTTP Request Tool with `$fromAI` exists in n8n 3.4.2. | build | open | WP0a. Fallback: a Call Workflow Tool per vault tool. |
| U13 | VRAM fits: an 8B model with Speaches, or a 4B model with `NUM_PARALLEL=2`. | owner | open | WP0b-target on the 2080 Super (see R37). Fallback: a 4B model, parallel 1. |
| U14 | Voice p50 end-of-speech to first audio is under 1 second on the target. | owner | open | WP0b-target. Fallback: a smaller model or a smaller prompt. |
| U15 | Pipecat has a per-turn hook for logging turns to vault-svc. | build | open | Verify in WP6. Fallback: a batch log at session end. |

## Issues

| ID | Description | Owner | Status | Mitigation |
|---|---|---|---|---|
| I1 | Hermes cannot run on local `hermes3:8b` (64k minimum context), so "local later" needs a different model or host. | owner | retired | Retired by D1: Hermes is dropped. |
| I2 | The built-in n8n Telegram Trigger is webhook-only. | build | mitigated | Handled by the Schedule plus `getUpdates` design in [ADR-019](adr/0019-telegram-through-n8n-long-poll.md). The workflows are templates and untested until Telegram credentials exist (D7, D9). |
| I3 | The Telegram bot token must sit in plaintext in the n8n workflow and database volume. | build | open | Accepted. Applies only when Telegram is enabled. |
| I4 | Repo drift from the target design: `AI Inbox` paths, the whole-vault mounts, `N8N_NET_INTERNAL`, the embed model, the static voice prompt. | build | open | Removed by the work packages. WP1 to WP4 are committed. Compose, env and the n8n and voice changes are still to do. |
| I5 | `n8n_net` must be recreated when its IPAM changes, because compose will not change the IPAM of an existing network. | build | open | The fixed subnets were for the egress proxy, which D9 defers. Add a runbook step when the proxy returns. |
| I6 | Hermes uppercase filenames conflict with the lowercase naming rule. | build | retired | Retired in v3: no Hermes files in the vault, and Hermes is dropped. |
| I7 | The v2 roster and switching design contradict ADR-035. | build | retired | Resolved by the v3 design ([ADR-035](adr/0035-one-orchestrator-two-instances.md)). |

## Dependencies

| ID | Description | Owner | Status | Mitigation |
|---|---|---|---|---|
| D1 | A cloud LLM provider account and key. None yet (D7). Needed only for cloud routes: `kit`, `auto` subagents, consolidation on cloud. The 64k-context requirement came from Hermes and no longer applies. | owner | open | Until supplied, every `cloud` and `auto` route falls back to local ([ADR-049](adr/0049-four-seed-agents-and-cloud-fallback.md)). Cloud routes are built but marked "untested, needs credentials" ([ADR-053](adr/0053-credential-dependent-routes-untested.md)). |
| D2 | A Telegram bot token from BotFather and the owner's chat id. None yet (D7). | owner | open | The Telegram workflows are built if time allows, otherwise left as templates, with live checks skipped (D9). Use a separate bot if a second Telegram poller is ever added: two pollers conflict with HTTP 409. |
| D3 | WhatsApp, the preferred interface, is deferred. | owner | open | Needs a bridge choice and an egress allowlist entry ([ADR-023](adr/0023-whatsapp-deferred.md)). |
| D4 | Pinned upstreams: the `obsidianmd/obsidian-skills` commit and the `ubuntu/squid` digest. | build | open | Pin when built. The Hermes digest, Node 24 digest and DSH lockfile pins are retired by D1. |
| D5 | Windows admin rights for `fsutil` if the Private probe fails. | owner | retired | Retired in v2: the Private mask and probe are removed. |
| D6 | A Tailscale account. | owner | open | Optional. Needed only for the mobile chat page over Tailscale. |
| D7 | Radar's verification of the Hermes assumptions. | build | retired | Retired in v3, and moot after D1. |
| D8 | A cloud LLM key and a squid allowlist entry reachable from `n8n_net`. | owner | open | Needed before cloud routes are enabled. The proxy is deferred (D9). Depends on D1. |
| D9 | Access to the RTX 2080 Super machine to run WP0b-target. | owner | open | The owner runs it tomorrow on the target machine (D9). Gates the final `LOCAL_MODEL` and `NUM_PARALLEL`. See R37. |
