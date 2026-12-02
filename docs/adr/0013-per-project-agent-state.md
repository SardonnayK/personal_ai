# ADR-013: Per-project agent state

- **Status:** Superseded by [ADR-026](0026-per-persona-memory-layout.md) (itself superseded by [ADR-037](0037-memory-log-consolidated-memory-shared-user.md))
- **Date:** 2026-12-02
- **Source:** v1 design ADR-013; v2 ADR delta

## Context

Hermes memory and session history would carry project A into project B sessions, and from there to the cloud. The memory store is a single directory.

## Decision

Per-project `HERMES_HOME` and `DSH_HOME` volumes. Hermes memories in `Project/<p>/_agents/hermes/memories`. `Machine/Agents` holds generic notes only.

## Consequences

- Superseded in v2: memory is per agent, not per project.

## Alternatives considered

- Shared memory in Machine (a cross-project leak to the cloud).
