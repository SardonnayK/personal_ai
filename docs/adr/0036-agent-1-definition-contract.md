# ADR-036: Definition contract `agent/1`

- **Status:** Amended by [ADR-047](0047-scoped-write-grants.md), [ADR-048](0048-agent-folders-memory-injection-consolidate-all.md), [ADR-049](0049-four-seed-agents-and-cloud-fallback.md), [ADR-050](0050-search-backend-seam.md), [ADR-051](0051-voice-pending-results-delivery.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-036 (Proposed in v3); committed contract `docs/contracts/agent-v1.md` (commit cffdbd9, "normative")
- **Supersedes:** [ADR-025](0025-persona-contract-persona-1.md)

## Context

`persona/1` never shipped. Voice, the n8n workflows and the scheduler need one definition format, and n8n has no YAML parser.

## Decision

- `machine/agents/<name>/agent.md` with `schema: agent/1`, `role` (`orchestrator` or `subagent`), a flat `model_hint`, `tool_profile` (`orchestrator`, `reader`, `writer`), optional `schedules` (subagents only) and a `## voice brief` of at most 400 tokens (orchestrator only).
- One parser: `vault-svc validate`, shared with runtime loading. Invalid definitions are skipped. An invalid orchestrator is fatal at startup.
- Only the owner edits `agent.md`. vault-svc refuses every LLM-tool write to `agent.md`, `memory.md` and `log/`.
- Tool profiles in `config/tool-profiles.json` (normative): orchestrator has 6 tools, reader 3, writer 5. `remember` is dropped.
- Prompt budgets assembled and capped in code for an 8,192-token context.

Amended by owner decisions D2, D3, D4 and D8; the committed contract carries those changes and wins over the v3 text where they differ.

## Consequences

- Where the contract and the v3 design differ, the owner decisions win (as `docs/contracts/agent-v1.md` states).
- The definition cannot be read when vault-svc is down, so vault-svc is a core service.

## Alternatives considered

- `persona/1` ([ADR-025](0025-persona-contract-persona-1.md)).
- Parsing YAML in n8n (no libraries available).
