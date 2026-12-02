# ADR-011: Personal append-only enforcement

- **Status:** Superseded by [ADR-028](0028-personal-write-policy.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-011 (owner decision 7, v1 numbering); v2 ADR delta

## Context

The owner wanted agents to append under `## Agent additions` in Personal notes only. A filesystem cannot express "append under a heading".

## Decision

- Voice: enforced in code. Append always inserts under `## Agent additions` at end of file, and lines matching `^#{1,2}\s` are rejected.
- Hermes and DSH: Personal mounted read-only with only `Personal/Inbox` writable. `AGENT_PERSONAL_READ_ONLY=false` gave a trusted mode that relied on prompt and skill only.

## Consequences

- Hermes and DSH could not append to existing Personal notes by default.
- Superseded by [ADR-028](0028-personal-write-policy.md), which replaces the heading rule with a confirm flow and an agent-owned daily note.

## Alternatives considered

- Trust the skill only.
- An append-only MCP server (rejected by [ADR-007](0007-direct-file-access-obsidian-connectors-no-mcp.md)).
