# ADR-040: Hermes as an MCP relay head

- **Status:** Superseded by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-040 (Proposed in v3); owner decision D1
- **Supersedes:** [ADR-032](0032-hermes-profile-per-persona.md)

## Context

The Hermes dashboard and mobile apps (Kyllene, Hermex, Ares) could front the orchestrator. Hermes has no documented pass-through chat mode.

## Decision

Hermes is a head only: one `relay` profile on a cheap cloud model, MCP-only toolset, no vault mount, no cron, bridges off. It forwards each message to an `mcp-orchestrator` workflow. It is not the scheduler. The v3 fallback was n8n's built-in Chat Trigger hosted chat page.

## Consequences

- Two LLM calls per Hermes turn (RAID R33).
- Superseded by owner decision D1. The fallback became the decision: the n8n chat page is the web head.

## Alternatives considered

- Hermes cron as the scheduler (a cloud LLM loop only to trigger n8n).
- The chat page as the primary head (this is what D1 chose).
