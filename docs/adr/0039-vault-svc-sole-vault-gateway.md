# ADR-039: vault-svc as the sole vault gateway

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v3 design ADR-039 (Proposed in v3); implemented in commit a6e2de1 ("feat(vault-svc): sole vault gateway with zone policy and pending results (WP4)"); `docs/contracts/vault-svc.openapi.yaml`
- **Supersedes (in part):** [ADR-031](0031-voice-agent-local-persona-runtime.md)
- **Amends:** [ADR-005](0005-n8n-isolation.md), [ADR-007](0007-direct-file-access-obsidian-connectors-no-mcp.md), [ADR-009](0009-zone-access-matrix.md)

## Context

n8n has no YAML parser, and Telegram or chat must not depend on the voice profile. Several processes needing vault access would each duplicate parsing and policy.

## Decision

`vault-svc` is a small Python service (grown from the planned ZonePolicy, parser and prompt-assembler code). It is the only process that reads or writes the vault. It owns parsing, zone policy, prompt assembly, the conversation log and confirmations. Everything else, n8n included, talks to it over HTTP on an internal network and mounts no vault. Bearer tokens carry scopes (`agent`, `system`, `memory`).

## Consequences

- One policy point and one test suite. A bug there affects all agents. Mitigations: sentinel review, and nothing else can reach the files.
- One more small container and a single point of failure (RAID R24). It is core-tier, with no profile.
- The status is Accepted on the basis of the committed implementation; v3 listed it as Proposed.

## Alternatives considered

- n8n reads files directly with a JS frontmatter parser: rejected for two parsers, two policies and a wider n8n mount.
- voice-agent serves the vault: rejected because Telegram would depend on the voice profile.
