# ADR-033: Autonomous work in Hermes cron

- **Status:** Superseded by [ADR-041](0041-scheduling-in-n8n.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-033; v3 ADR delta

## Context

Scheduled and autonomous jobs needed a runner.

## Decision

Only Hermes cron runs scheduled work, per profile. Job prompts tell the agent to write results into the vault (cron has no vault delivery target). A nightly `memory-consolidate` job runs per persona.

## Consequences

- Superseded in v3: n8n fires schedules natively. A Hermes cron would spend a cloud LLM loop only to trigger n8n ([ADR-041](0041-scheduling-in-n8n.md)).

## Alternatives considered

- None recorded in the source.
