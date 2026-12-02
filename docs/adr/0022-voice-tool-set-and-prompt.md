# ADR-022: Voice tool set and prompt

- **Status:** Amended by [ADR-036](0036-agent-1-definition-contract.md), [ADR-043](0043-voice-delegation-async.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-022; v2 and v3 ADR deltas

## Context

An 8B model with an 8k context handles few tools reliably.

## Decision

v1: seven tools (`search_notes`, `read_note`, `list_notes`, `create_note`, `append_to_note`, `set_active_project`, `propose_pattern`) plus a condensed conventions block of about 250 tokens.

What changed:
- v2: nine capability-gated tools with a confirm flow and a budgeted prompt.
- v3: six orchestrator tools with identical names in voice and n8n, and an asynchronous `delegate` ([ADR-036](0036-agent-1-definition-contract.md), [ADR-043](0043-voice-delegation-async.md)).

## Consequences

- At most six tools per profile, the community mitigation for small-model tool calling.

## Alternatives considered

- The five existing tools plus folder-only rules.
- MCP tools (too many for an 8B model).
