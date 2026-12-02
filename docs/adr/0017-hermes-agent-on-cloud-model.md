# ADR-017: Hermes Agent on a cloud model

- **Status:** Superseded by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-017; v2 and v3 ADR deltas; owner decision D1

## Context

Hermes Agent needs a model with at least 64k context, which the local 8k setup cannot serve.

## Decision

Pinned `v0.23.6`, `provider: custom` from `.env`, messaging bridges off, dashboard and webapp with basic auth on loopback, skills through a read-only `external_dirs`, lazy installs off. v2: one volume and a profile per persona ([ADR-032](0032-hermes-profile-per-persona.md)). v3: a relay head ([ADR-040](0040-hermes-mcp-relay-head.md)).

## Consequences

- Personal and project data would have gone to the provider.
- Superseded by owner decision D1: Hermes is dropped.

## Alternatives considered

- `hermes plugins install obsidian` (GitHub egress, includes the CLI skills).
- A local 8B model (blocked by the 64k minimum).
