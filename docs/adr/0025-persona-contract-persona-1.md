# ADR-025: Persona contract `persona/1`

- **Status:** Superseded by [ADR-036](0036-agent-1-definition-contract.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-025; v3 ADR delta (v3 notes that `persona/1` never shipped)

## Context

Heads need one definition format for personas.

## Decision

`machine/agents/<name>/agent.md` with YAML frontmatter (`schema: persona/1`, `heads`, `default_for`, `tools`, `model_hints`, `voice`, `schedules`) plus a body and a `## voice brief`. A capability vocabulary and a validator.

## Consequences

- Superseded before it shipped. `agent/1` ([ADR-036](0036-agent-1-definition-contract.md)) matches the folder name and adds `role`, a flat `model_hint` and `tool_profile`.

## Alternatives considered

- None recorded in the source.
