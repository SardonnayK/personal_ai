# ADR-037: Memory as a conversation log, consolidated `memory.md` and shared `user.md`

- **Status:** Amended by [ADR-048](0048-agent-folders-memory-injection-consolidate-all.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-037 (Proposed in v3)
- **Supersedes:** [ADR-026](0026-per-persona-memory-layout.md)

## Context

Voice and text instances must share one continuous memory. Hermes-format memory files are gone from the vault.

## Decision

- Short-term: `machine/agents/sol/log/yyyy-mm-dd.md`, appended only by vault-svc `/turns`. The prompt endpoint injects the tail.
- Long-term: `machine/agents/<name>/memory.md` (at most 2,200 characters per agent) and `machine/shared/user.md` (at most 1,400 characters about the owner, shared by all agents).
- The only writer is the `consolidate` workflow (02:30). It runs the `scribe` subagent, then the workflow, not an LLM tool, writes through `PUT /agents/{name}/memory` and `PUT /shared/user` with the consolidate-scope token. vault-svc keeps `memory.prev.md`.

## Consequences

- A Telegram or chat turn sees voice turns from minutes earlier, and the reverse.
- Plain-text transcripts sit in the vault (RAID R31).
- Owner decision D2 extends consolidation to every agent ([ADR-048](0048-agent-folders-memory-injection-consolidate-all.md)).

## Alternatives considered

- n8n Simple Memory (lost on restart, keyed per workflow, cannot span voice).
- Postgres or Redis (a new stateful service and a second source of truth).
