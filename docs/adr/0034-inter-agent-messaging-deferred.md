# ADR-034: Inter-agent messaging deferred

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v2 design ADR-034; kept in v3

## Context

Agents share a vault but have no way to message each other.

## Decision

No inter-agent messaging for now. Each agent keeps its own `index.md`, and agents read another agent's `index.md` before its folder. Messaging can be added later as a layer on the same indexes.

## Consequences

- Cross-agent coordination goes through the orchestrator's `delegate` tool ([ADR-035](0035-one-orchestrator-two-instances.md)).

## Alternatives considered

- None recorded in the source.
