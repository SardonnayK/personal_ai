# ADR-029: Patterns written directly to `project/_patterns`; no IP guard

- **Status:** Accepted
- **Date:** 2026-12-02 (recorded in the v2 design; the date of the owner's choice is not in the sources)
- **Source:** v2 design ADR-029; v3 ADR delta (kept)
- **Supersedes:** [ADR-014](0014-pattern-promotion-via-proposed.md)

## Context

v1 routed pattern drafts through `_Proposed` to stop client details leaking between projects. The owner decided the Project zone has no IP guard, since the owner owns all projects.

## Decision

Agents write reusable patterns straight into `project/_patterns/`. There is no `_Proposed` folder and no technical IP guard. Agents genericise patterns by instruction (no client, product or project names), through `AGENTS.md` and the agent definitions.

## Consequences

- RAID R3 is retired.
- Nothing stops an agent writing project-specific content into a pattern. The instruction is the only control.

## Alternatives considered

- A per-project outbox, or `_Proposed` approval ([ADR-014](0014-pattern-promotion-via-proposed.md)).
