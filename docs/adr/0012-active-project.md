# ADR-012: Active project per head

- **Status:** Superseded by [ADR-027](0027-one-knowledge-base-for-all-heads.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-012; v2 ADR delta (owner decision 10 made the concept obsolete)

## Context

Hermes and DSH were to work on one project at a time without seeing others.

## Decision

Per-head env vars (`VOICE_ACTIVE_PROJECT`, `HERMES_ACTIVE_PROJECT`, `DSH_ACTIVE_PROJECT`). Restart-to-switch for Hermes and DSH through `project.sh use`. Voice mounted the whole Project tree with code enforcement and reset its LLM context on a switch.

## Consequences

- Superseded: there is no per-project isolation in v2 and later. All heads share one knowledge base ([ADR-027](0027-one-knowledge-base-for-all-heads.md)).

## Alternatives considered

- Restart for voice (breaks the call).
- One global active project (contradicts "per head").
