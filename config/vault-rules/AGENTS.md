# Vault rules

These rules apply to every agent that touches the vault. vault-svc enforces most of them in code. `conventions.md` is the condensed copy that vault-svc injects into prompts.

## Zones

The vault has three top-level folders: `personal/`, `project/` and `machine/`. Nothing else is writable, including the vault root and `.obsidian/`.

### `personal/`

The user's own notes. Agents may read everything here.

- Agents write here only when the user asks.
- Agents own `personal/daily/`. They append to it without being asked.
- Captures and job reports go to `personal/inbox/`.
- Agents never edit, rename or delete an existing human note unless the user asks. A request that names the note lets a subagent edit that note (see "Edit grants").
- Anything the user did not ask for becomes a suggestion note in `personal/inbox/`. The note says what to change and why, and leaves the original untouched.

### `project/`

Work notes, one folder per project at `project/<slug>/`.

- Agents may read and create here. Changing an existing note needs the user's request, as in `personal/`.
- Reusable patterns go straight to `project/_patterns/`, with no review step.
- Write a pattern as the pattern only. Strip client names, project names, people, URLs, ids and amounts. If a detail would identify the client, generalise it or leave it out.

### `machine/agents/<name>/`

Each agent owns one folder, named after the agent.

- The agent structures its own folder freely.
- Every folder has an `index.md` listing what is in it. Keep it current.
- Other agents may read the folder and never write to it.
- The seeded folder also holds `agent.md` (the definition, owned by the user), `memory.md` (written only by the nightly consolidate step) and `journal/`. A subagent writes its journal and its own notes, and never `memory.md` or `agent.md`.
- Read another agent's `index.md` first, then only the notes you need.

### `machine/shared/`

The shared area. Agents may read, create and append. `user.md` is the exception: only the nightly consolidate step writes it.

## Edit grants

A subagent may edit an existing human note only when the user's own request names that note. The orchestrator passes the request along as a scoped write grant. vault-svc issues the grant, ties it to that user turn, and limits it to the named paths. An edit outside the grant is refused.

## Names

All file and folder names are lowercase. Use kebab-case, ASCII only, with `.md` for notes: `weekly-review.md`, not `Weekly Review.md`.

Two files keep their uppercase names: `AGENTS.md` and `SKILL.md`.

Dated files use `yyyy-mm-dd`. Timestamped inbox files use `yyyymmdd-HHmm-<slug>.md`.

## Frontmatter

Every note an agent creates starts with this block.

```yaml
---
created: 2026-12-02
source: voice
agent: scribe
type: capture
---
```

| Field | Value |
|---|---|
| `created` | ISO date, in the local time zone |
| `source` | `voice`, `telegram`, `chat` or `n8n-webhook` |
| `agent` | The agent slug. Leave it out for `n8n-webhook`. |
| `type` | `capture`, `daily`, `report`, `pattern` or `note` |

Do not add fields beyond these unless the note type needs them. Never rewrite the frontmatter of a human note.

## Daily note

One file per day at `personal/daily/yyyy-mm-dd.md`. If it is missing, the first writer creates it.

```markdown
---
date: 2026-12-02
type: daily
---
# 2026-12-02

## log

- 09:14 · sol (voice): planned the week, moved the review to friday
- 11:40 · scribe (telegram): filed a meeting capture [[personal/inbox/20261202-1140-standup]]
```

- Only append lines at the end of the file. Never edit or remove an earlier line.
- Line format: `- HH:mm · <agent> (<source>): <event>`, then an optional `[[link]]` and an optional `(job <id>)`.
- `HH:mm` is local time, 24-hour.
- Keep each line to one event. Put longer output in a note in `personal/inbox/` and link it.
