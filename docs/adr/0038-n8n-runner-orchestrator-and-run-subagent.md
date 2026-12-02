# ADR-038: n8n runner: orchestrator workflow and a generic run-subagent workflow

- **Status:** Proposed
- **Date:** 2026-12-02
- **Source:** v3 design ADR-038; `docs/contracts/run-subagent.md`
- **Supersedes (in part):** [ADR-031](0031-voice-agent-local-persona-runtime.md)

## Context

n8n AI Agent nodes need a fixed tool set on the canvas. Assuming the model field accepts an expression (U2) was unverified.

## Decision

An `orchestrator` workflow (the text instance) and one generic `run-subagent` workflow with a fixed `{reader, writer} x {local, cloud}` matrix behind a Switch. The toolset is fixed on the canvas by design. `scripts/check-workflows.sh` asserts that tool node names match `config/tool-profiles.json`. vault-svc enforces caller rights server-side.

The `mcp-orchestrator` workflow listed in v3 is removed by owner decision D1 ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)). `run-subagent` gains the scoped write grant ([ADR-047](0047-scoped-write-grants.md)) and the pending-results step ([ADR-051](0051-voice-pending-results-delivery.md)).

## Consequences

- Avoids assumption U2.
- Canvas nodes cannot be renamed freely, and the canvas can drift from the profiles (RAID R34).

## Alternatives considered

- One agent node with a dynamic model and tool set (depends on U2).
