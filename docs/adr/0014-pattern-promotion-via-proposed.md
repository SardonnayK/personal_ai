# ADR-014: Pattern promotion through `_Patterns/_Proposed`

- **Status:** Superseded by [ADR-029](0029-patterns-direct-to-project-patterns.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-014; v2 ADR delta

## Context

Reusable patterns written from one project could leak project-specific content.

## Decision

Drafts go to `Project/_Patterns/_Proposed`. The owner approves by moving a draft. Voice was create-only there.

## Consequences

- Drafts were readable by every head (v1 risk R3).
- Superseded: the owner owns all projects, so there is no IP guard ([ADR-029](0029-patterns-direct-to-project-patterns.md)).

## Alternatives considered

- A per-project outbox `Project/<p>/_outbox/patterns/`.
