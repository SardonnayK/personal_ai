# ADR-008: Vault tree and idempotent scaffold

- **Status:** Amended by [ADR-027](0027-one-knowledge-base-for-all-heads.md), [ADR-030](0030-lowercase-naming-and-case-guard.md), [ADR-037](0037-memory-log-consolidated-memory-shared-user.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-008; v2 and v3 ADR deltas

## Context

A new vault needs a fixed, scaffolded structure that setup can create without touching anything the owner has.

## Decision

v1 tree: `Personal` (Inbox, Daily, Meetings, Retros, Private), `Machine` (per-head agent folders, Learnings, Scripts), `Project` (`_Patterns`, `_Proposed`, one folder per project). No `Machine/Inbox`. Project names match `^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$`, and a leading `_` is reserved. The setup script only runs `mkdir -p` on missing folders and never moves, renames or deletes.

What changed:
- v2: lowercase names ([ADR-030](0030-lowercase-naming-and-case-guard.md)), `machine/shared`, no Private and no `_Proposed` ([ADR-027](0027-one-knowledge-base-for-all-heads.md)).
- v3: agent folders hold `agent.md`, `index.md`, `memory.md`, `journal/` and, for the orchestrator, `log/`; `machine/shared/user.md` exists ([ADR-037](0037-memory-log-consolidated-memory-shared-user.md)).
- Current seed agents: [ADR-049](0049-four-seed-agents-and-cloud-fallback.md).

## Consequences

- Root-level notes outside the zones are invisible to agents.
- Setup is safe to re-run.

## Alternatives considered

- A `Machine/Inbox` handoff (YAGNI).
- Project names with spaces (break Docker volume names).
