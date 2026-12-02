# ADR-032: Hermes profile per persona

- **Status:** Superseded by [ADR-040](0040-hermes-mcp-relay-head.md) (itself superseded by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md))
- **Date:** 2026-12-02
- **Source:** v2 design ADR-032 (proposed, pending Radar); `v2-radar-reconciliation.md`; v3 ADR delta

## Context

Hermes needed to run each persona on the cloud model, with schedules.

## Decision

`agents.sh sync-hermes` creates one Hermes profile per persona. The Radar reconciliation overrode two points: `SOUL.md` is a rendered frontmatter-free copy of the agent body, not a symlink, and the memories symlink onto the Windows bind is unverified (fallback: memories stay in the Hermes volume and are copied out).

## Consequences

- Superseded in v3 by a single relay profile, and then by the removal of Hermes.

## Alternatives considered

- None recorded in the source.
