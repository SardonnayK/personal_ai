# ADR-026: Per-persona memory layout

- **Status:** Superseded by [ADR-037](0037-memory-log-consolidated-memory-shared-user.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-026; v3 ADR delta
- **Supersedes:** [ADR-013](0013-per-project-agent-state.md)

## Context

Memory was per project in v1. v2 made agents personas with their own folders.

## Decision

Each persona folder holds `index.md`, Hermes-format `memories/` (`MEMORY.md`, `USER.md`) with Hermes as the single writer, and an append-only `journal/`.

## Consequences

- Superseded in v3: no Hermes files in the vault. `memory.md` per agent and `machine/shared/user.md`, written only by the consolidate workflow ([ADR-037](0037-memory-log-consolidated-memory-shared-user.md)).

## Alternatives considered

- None recorded in the source.
