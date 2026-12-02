# Agent definition contract `agent/1` (normative)

Status: normative. Machine-readable parts: `config/agent.schema.json` (frontmatter) and `config/tool-profiles.json` (tools). Where this file and the v3 design differ, the user decisions D1-D4 (2026-12-02) win and are marked below.

The heads are voice, the n8n hosted chat page, and Telegram (later). There are no Hermes, DSH or MCP callers (D1).

## 1. Location and ownership

- Every agent lives in `machine/agents/<name>/`. The folder name is the identity.
- Each folder contains:

| Path | Purpose | Written by |
|---|---|---|
| `agent.md` | definition (this contract) | owner only |
| `index.md` | what this agent knows and where; hand-curated map | owner, and the agent itself (D2) |
| `memory.md` | long-term memory, at most 2,200 characters | `consolidate` workflow only |
| `memory.prev.md` | previous memory, kept by vault-svc on each PUT | vault-svc |
| `journal/yyyy-mm-dd.md` | per-day record of the agent's jobs and notes | the agent, run-subagent (system) |
| `notes/` (optional) | the agent's own notes | the agent |
| `log/yyyy-mm-dd.md` | conversation log, orchestrator only | vault-svc `/turns` only |
| `agent.proposed.md` | proposed change to `agent.md` | the agent |

- vault-svc refuses every LLM-tool write to `agent.md`, `memory.md`, `memory.prev.md` and `log/**`, on every path and for every caller, including the agent's own folder (D2). This is code-enforced; no other process mounts the vault.
- A subagent may write inside its own folder: `journal/`, `notes/`, `index.md`, `agent.proposed.md` (D2). It never writes another agent's folder.
- Consolidation runs for every enabled agent (D2), not only `sol`. See section 7.

## 2. Format

```yaml
---
schema: agent/1            # contract major; vault-svc skips unknown majors (logged)
name: kit                  # REQUIRED; == folder name; ^[a-z][a-z0-9-]{1,31}$
version: 1                 # REQUIRED int >= 1; owner bumps on every edit; logged as name@version
display_name: Kit          # REQUIRED; spoken/UI label
role: subagent             # REQUIRED; orchestrator | subagent
description: ...           # REQUIRED; <= 120 chars; roster line and delegate hint
enabled: true              # optional, default true
model_hint: cloud          # REQUIRED; see section 4
tool_profile: writer       # REQUIRED; orchestrator => orchestrator; subagent => reader | writer
max_iterations: 5          # optional 1..10, default 5
tts_voice: af_heart        # orchestrator only, optional (Kokoro voice)
greeting: "Sol here."      # orchestrator only, optional, <= 80 chars
schedules:                 # subagent only, optional
  - id: evening-wrap       # slug ^[a-z][a-z0-9-]{0,31}$, unique per agent
    at: "21:00"            # HH:mm in the vault-svc TZ
    days: daily            # daily | weekdays | weekends | comma list mon,tue,...
    task: "..."            # <= 600 chars
---
# instructions
Full body. Used by cloud routes and by local routes (truncated, see section 6).

## voice brief
Orchestrator only, REQUIRED, at most 400 tokens. Used by the voice instance and by the text instance on local.
```

## 3. Validator rules

`vault-svc validate` is the single parser, shared with runtime loading (wrapped by `scripts/agents.sh validate`). The JSON Schema covers frontmatter shape and the role-conditional rules; the rest is code.

1. The directory name matches the slug regex and `name` equals it.
2. No case-insensitive duplicate names in `machine/agents/`.
3. Exactly one enabled `role: orchestrator`, with `tool_profile: orchestrator` and `model_hint` in {local, cloud}.
4. Subagents: `tool_profile` in {reader, writer}, `model_hint` in {local, cloud, auto}, no `tts_voice`/`greeting`.
5. Schedules only on subagents; each `id` unique within the agent; `days` and `at` parse.
6. Token budgets, estimated as `len/4`:
   - orchestrator `## voice brief` at most 400 tokens (error);
   - body of a `local` or `auto` subagent at most 1,200 tokens (error);
   - body of a `cloud` agent at most 4,000 tokens (soft warning), and a warning when it exceeds 1,200 because the local fallback truncates it (section 4).
7. `index.md` exists.
8. Failure behaviour: invalid definitions are skipped, never half-loaded. An invalid orchestrator is fatal at startup: `/health` reports `degraded` and the heads answer "definition invalid, run agents.sh validate".

## 4. Model routing and the cloud fallback (D3)

`model_hint` values:

| Role | Allowed | Meaning |
|---|---|---|
| orchestrator | `local`, `cloud` | applies to the text instance only; voice is always local |
| subagent | `local`, `cloud`, `auto` | `auto` = cloud while voice is live, else local |

Resolution (run-subagent step "Resolve route" and the orchestrator's model Switch):

1. `auto` -> `cloud` if voice is live, else `local`.
2. **If the result is `cloud` and no cloud provider is configured (`CLOUD_ENABLED=false`, or `CLOUD_MODEL` unset), the route falls back to `local`.** This applies to explicit `cloud` and to `auto` alike. It is silent to the model and noted in the job result (`route` field, `fallback: true`). There are no cloud credentials yet (D7), so every route is local until they exist.
3. `route = <tool_profile>:<model>`.

Seeds (D3): `sol` (orchestrator, local), `scribe` (writer, auto), `scout` (reader, auto), `kit` (writer, cloud).

## 5. Tool profiles

Normative list in `config/tool-profiles.json`; at most 6 tools per profile.

| Profile | Tools | Count |
|---|---|---|
| orchestrator | `search_notes`, `read_note`, `write_note`, `confirm_write`, `log_today`, `delegate` | 6 |
| reader | `search_notes`, `read_note`, `list_notes` | 3 |
| writer | reader + `write_note`, `log_today` | 5 |

- `delegate(agent, task, edit_paths=[])` carries the grant request (D2, section 8). It does not add a tool.
- `write_note(path, text, mode="append")`: `mode` is `append` or `replace`; `replace` is accepted on a granted path and on files inside the agent's own folder (so it can keep `index.md` current); never on any other existing note.
- Search goes through a backend seam (D4): `SEARCH_BACKEND=keyword` now, `embed` later (nomic-embed-text, stubbed, not implemented). The tool signature and result shape do not change; see the OpenAPI `SearchResult.backend` field.
- `remember` does not exist: "remember X" goes into the conversation log and consolidation prioritises such lines.

## 6. Prompt assembly and budgets

vault-svc assembles `GET /agents/{name}/prompt` and caps each part in code. Local model, 8,192 context.

| Part | Voice | Text (local) | Subagent (local) |
|---|---|---|---|
| Base | 150 | 150 | 200 |
| Vault conventions, condensed | 200 | 200 | 250 |
| Header + voice brief, or body | 400 | 400 | 1,200 |
| Own `memory.md` (2,200 chars) | 550 | 550 | 550 |
| `machine/shared/user.md` (1,400 chars) | 350 | 350 | 0 |
| Own `index.md` (1,500 chars, D2) | 0 | 0 | 375 |
| Recent cross-head turns (orchestrator log tail) | 600 | 1,200 | 0 |
| Roster line | 100 | 100 | 0 |
| Pending-results block (D8): at most 3 lines, about 120 tokens | 120 | 120 | 0 |
| Tool schemas | 800 | 800 | 700 |
| Task | - | - | 600 |
| Fixed total | about 3.3k | about 3.9k | about 3.9k |

- **Pending-results block (D8).** Built by vault-svc from the durable pending queue (`GET /pending/block`), not from the log tail. It lists every undelivered result, oldest first, regardless of session or head, so a result survives a hang-up, a restart and a new session on any head. Format: at most 3 lines, `- [<job_id>] <agent>: <task, 30 chars> -> <summary>` with `[[path]]` when a report exists; when more than 3 are pending the block shows 2 results and `+N more pending`. Capped at 120 tokens in code. Orchestrator turns re-fetch it every turn (voice: `GET /pending/block`; text: part of `GET /agents/{name}/prompt`). The base prompt tells the model to bring a result up only when the talk touches it, never to interrupt the current thread, and to end the reply that mentions it with the marker `[delivered:<job_id>]` (heads strip the marker and call `POST /pending/{job_id}/delivered`). Job lines in the conversation log whose job is still pending are left out of the log tail so a result is not shown twice.
- D2: every subagent prompt includes that agent's own `memory.md` and `index.md`, injected at spin-up, so it has its previous knowledge. The orchestrator also gets `index.md` on demand through `read_note`, not injected.
- `read_note` is capped at 4,000 characters.
- Cloud: body uncapped, log tail up to 4,000 tokens.
- Local routes for a cloud-hinted agent: the prompt endpoint takes `model=local|cloud` (default `local`) and truncates the body to 1,200 tokens (marker `[truncated]`) for local. run-subagent re-requests with `model=cloud` when the route resolves to cloud.

## 7. Memory and consolidation

- Short-term: `machine/agents/sol/log/yyyy-mm-dd.md`, appended only by `/turns`. Format in `run-subagent.md`.
- Long-term: `machine/agents/<name>/memory.md` per agent (2,200 chars max) and shared `machine/shared/user.md` (1,400 chars max).
- The `consolidate` workflow (02:30) runs for every enabled agent (D2):
  1. `GET /agents/{name}/consolidation-input` returns the current memory, the journal since the last consolidation, and for `sol` the conversation log.
  2. A `scribe` job (cloud if available, else local) writes the new memory. `remember ...` lines take priority.
  3. The workflow, not an LLM tool, writes it with `PUT /agents/{name}/memory`; `user.md` through `PUT /shared/user`. Both need the `memory` scope token.
  4. vault-svc keeps `memory.prev.md` and appends `consolidated through <date>` to the agent's journal.

## 8. Write rights and the scoped write grant (D2)

Amends the v3 "subagents propose only" rule.

| Target | Orchestrator | Subagent writer | Subagent reader |
|---|---|---|---|
| Existing human note under `personal/**` | append after `confirm_write`; never replace | edit only under a valid grant naming the path; else suggestion note | none |
| New note in `personal/inbox/` | create | create | none |
| `project/**` | read, create; existing needs confirm | read; create new only | none |
| `project/_patterns/` | create, append own | create, append own | none |
| `machine/agents/<self>/` | `journal/`, `notes/`, `index.md` | same | journal only through the system (run-subagent) |
| `memory.md`, `agent.md`, `log/` | never | never | never |
| `machine/agents/<other>/`, `machine/shared/user.md` | read | read | read |

- **Grant.** vault-svc issues a grant (`POST /grants`) only when every requested path exists under `personal/**` and is named in the user's turn (`turn_id`) in the stated session. "Named" means the full path, the path without `.md`, folder plus basename (`meetings/plan`), or a `[[link]]`, compared case-insensitively with `-`, `_` and space treated as equal. A bare basename counts only if it is unique across `personal/**` and at least 4 characters long (without `.md`). A grant is bound to one `job_id`, one `session_id`, one `turn_id`, one agent, and the listed paths (at most 5); it expires when the job ends (`DELETE /grants/{id}`) or after 30 minutes. Readers cannot hold grants. Tool calls present it as `X-Grant` and must also send `X-Job` equal to the grant's `job_id` and `X-Session` equal to its `session_id`; a missing or different header fails with `403 write_not_granted`.
- **Grant writes.** A `replace` first backs the note up to `/data/backups/<ts>-<path-slug>.md`. A granted write may not add or change `agent:` frontmatter (`403 write_forbidden`).
- **Confirmation.** `write_note` on an existing human note returns `needs_confirmation`, a `token` and a server-generated `confirm_prompt` (`Append N chars to <path>: <first 80 chars>?`) that the orchestrator puts to the owner. Only the first user turn after the token was issued can confirm it, and only if it is a yes; a first answer that is not a yes kills the token. A new token retires older ones in the same session. Tokens expire after 3 turns or 10 minutes.
- **Paths.** Components with `~`, `:<>"|?*`, control or format characters, a trailing dot or space, or a Windows reserved device name are refused; paths are NFC-normalised, decided on the resolved path, and existing components must match the directory listing verbatim. `job` values (and `X-Job`) match `^[A-Za-z0-9._-]{1,64}$`.
- **Audit.** Every vault write appends a metadata-only line to `/data/audit.log` (agent, job, session, path, mode, bytes, decision).
- Anything the user did not name becomes a **suggestion note** in `personal/inbox/` (frontmatter `type: suggestion`, `target: <path>`, `agent`, `job`), never an edit.
- Without a grant, a write to an existing human note returns `403 write_not_granted`.

## 9. Field coverage by consumer

| Field | voice-agent | orchestrator wf | run-subagent wf | scheduler wf |
|---|---|---|---|---|
| name, version | logged | logged | logged, in report frontmatter | job key |
| display_name, description | roster line | roster line | - | - |
| role | must be orchestrator | must be orchestrator | must be subagent | - |
| enabled | yes | yes | yes | yes |
| model_hint | ignored (always local) | Switch with section 4 fallback | Resolve route (section 4) | - |
| tool_profile | asserted | asserted | route key | - |
| max_iterations | code cap 3 tool calls per turn | agent option | agent option | - |
| tts_voice, greeting | yes | no | no | no |
| schedules | no | no | no | yes (`/schedules/due`) |
| voice brief / body | voice brief | voice brief (local) or body (cloud) | body | - |

## 10. Versioning

- `schema` is the contract major; `version` is the agent revision.
- vault-svc caches by mtime, so an edit applies on the next turn on every head.
- History: Obsidian File Recovery plus host backup.
