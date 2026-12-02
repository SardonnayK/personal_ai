# ADR-044: Subagents propose edits to human notes

- **Status:** Amended by [ADR-047](0047-scoped-write-grants.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-044 (Proposed in v3, open question Q2)
- **Amends:** [ADR-028](0028-personal-write-policy.md)

## Context

Subagents run unattended and read notes that may contain prompt injection. A confirm turn is not available to them.

## Decision

Subagents never modify existing human notes. They return proposed edits ("PROPOSED EDIT" with path and text), and the orchestrator applies them with `write_note` only after the owner agrees. They have no delete tools.

## Consequences

- The blast radius of an injection through a note is limited to new notes and the log (RAID R20).
- Owner decision D2 amends this: a subagent may edit a note the user's own request names, under a scoped grant ([ADR-047](0047-scoped-write-grants.md)). Propose-only remains the rule for anything not named.

## Alternatives considered

- Allow edits when the task names the path (the v3 open question; chosen by the owner in D2).
