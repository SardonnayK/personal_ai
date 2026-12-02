# ADR-031: voice-agent as local persona runtime with `/internal/turn`

- **Status:** Superseded by [ADR-038](0038-n8n-runner-orchestrator-and-run-subagent.md), [ADR-039](0039-vault-svc-sole-vault-gateway.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-031; v3 ADR delta

## Context

n8n cannot parse YAML (no libraries in the Code node), so it cannot read agent definitions itself.

## Decision

The voice-agent exposes `POST /internal/turn` and is the one parser (Python and pydantic). n8n is a transport only. Telegram chat goes through it.

## Consequences

- Telegram chat would have depended on the voice profile running (a single point of failure).
- Superseded in v3: the n8n orchestrator workflow runs the text instance, and vault-svc is the one parser ([ADR-038](0038-n8n-runner-orchestrator-and-run-subagent.md), [ADR-039](0039-vault-svc-sole-vault-gateway.md)).

## Alternatives considered

- n8n parses definitions itself (two parsers, high format-drift risk).
