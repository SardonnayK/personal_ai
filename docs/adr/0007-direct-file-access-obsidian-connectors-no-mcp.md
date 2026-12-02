# ADR-007: Obsidian Connectors skills for format knowledge; no Obsidian MCP server

- **Status:** Amended by [ADR-039](0039-vault-svc-sole-vault-gateway.md)
- **Date:** 2026-12-02 (recorded in the v1 design; the date of the owner's choice is not in the sources)
- **Source:** v1 design ADR-007; owner decision 5 (v1 numbering), reaffirmed in v2; v3 ADR delta

## Context

There is no official Obsidian MCP server. REST-plugin servers need the Obsidian app running. Policy-aware servers are young and have advisories. The official Obsidian Connectors are format skills (obsidianmd/obsidian-skills).

The owner chose the Connectors (official agent skills) over a third-party MCP. `docs/research/obsidian-mcp.md` recommends cyanheads; this ADR supersedes that recommendation.

## Decision

- Agents get vault format knowledge from the Obsidian Connectors skills: `obsidian-markdown`, `obsidian-bases` and `json-canvas`, vendored at a pinned commit under `vendor/obsidian-skills/`. `obsidian-cli` and `obsidian-headless` are skipped.
- Voice gets a condensed conventions block in its prompt.
- Access control is by per-container zone mounts, with finer rules in code.

Amendment (v3, [ADR-039](0039-vault-svc-sole-vault-gateway.md)): agents reach the vault through vault-svc over HTTP. The vendored skills stay for any future agent with direct vault access. MCP was used in v3 only as the Hermes-to-n8n transport ([ADR-040](0040-hermes-mcp-relay-head.md)), never for vault access, and that path is now dropped.

## Consequences

- No dependency on the Obsidian app running.
- Kernel-enforced zones in v1 and v2. Under v3 the same policy lives in vault-svc.

## Alternatives considered

- cyanheads path-policy instances.
- mcpvault per zone.
- A third-party MCP server in general (young, advisories, app dependency).
