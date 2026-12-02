# ADR-020: Private toggle for local heads

- **Status:** Superseded by [ADR-027](0027-one-knowledge-base-for-all-heads.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-020; v2 ADR delta

## Context

Local heads (voice, DSH on Ollama) run no cloud model, so the owner might want them to see Private while cloud heads never do.

## Decision

`PRIVATE_VISIBLE_TO_LOCAL` with a derived mount source for voice and DSH only, read-only, with startup guards that fail closed. n8n was treated as cloud-exposed.

## Consequences

- Superseded: Private is no longer hidden, so the toggle and guards are removed ([ADR-027](0027-one-knowledge-base-for-all-heads.md)).

## Alternatives considered

- Per-head toggles.
