# ADR-041: Scheduling in n8n from vault-defined schedules

- **Status:** Amended by [ADR-052](0052-prototype-scope-deferrals.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-041 (Proposed in v3); owner decision D9
- **Supersedes:** [ADR-033](0033-autonomous-work-in-hermes-cron.md)

## Context

Firing a schedule needs no LLM. Subagent definitions carry `schedules`.

## Decision

A `scheduler` workflow runs on a Schedule Trigger every 5 minutes, calls `GET /schedules/due`, deduplicates in workflow static data and runs `run-subagent` with `caller: "schedule"`. `consolidate` (02:30) is a fixed workflow.

## Consequences

- Amended by D9 ([ADR-052](0052-prototype-scope-deferrals.md)): the scheduler and nightly consolidate are built if cheap and are not a prototype blocker.

## Alternatives considered

- Hermes cron ([ADR-033](0033-autonomous-work-in-hermes-cron.md)).
