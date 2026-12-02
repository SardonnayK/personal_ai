# ADR-009: Zone access matrix

- **Status:** Amended by [ADR-027](0027-one-knowledge-base-for-all-heads.md), [ADR-039](0039-vault-svc-sole-vault-gateway.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-009; v2 and v3 ADR deltas

## Context

Containers must see only the parts of the vault they need.

## Decision

v1: a per-zone, per-head access matrix enforced by Docker mounts (M), tool code (C) and prompt (P). No root mounts. `.obsidian` is never mounted. Ollama is unmounted. n8n is limited to the inbox.

What changed:
- v2 ([ADR-027](0027-one-knowledge-base-for-all-heads.md)): the same knowledge for every head.
- v3 ([ADR-039](0039-vault-svc-sole-vault-gateway.md)): only vault-svc mounts the vault. The matrix is enforced in vault-svc code by caller class.

## Consequences

- Notes outside the zones (vault root, `.obsidian`, new top-level folders) are never reachable.
- Under v3, vault-svc is the single policy point.

## Alternatives considered

- A whole-vault read-only mount (exposes Private and every project).
