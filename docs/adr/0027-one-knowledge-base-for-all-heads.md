# ADR-027: One knowledge base for all heads; no Private folder

- **Status:** Accepted
- **Date:** 2026-12-02 (recorded in the v2 design as owner decision 7; the date of the owner's choice is not in the sources)
- **Source:** v2 design ADR-027; v3 ADR delta (kept)
- **Supersedes:** [ADR-010](0010-hiding-private-folder.md), [ADR-012](0012-active-project.md), [ADR-020](0020-private-toggle-for-local-heads.md)
- **Amends:** [ADR-008](0008-vault-tree-and-idempotent-scaffold.md), [ADR-009](0009-zone-access-matrix.md)

## Context

v1 hid `Personal/Private` behind a mask and probe, and isolated projects per head. The owner dropped the hidden Private folder, because agents may see everything.

## Decision

Every head has the same knowledge: three zones (`personal`, `project`, `machine`), mounted or served, never the vault root. No Private mask, no probe, no active-project isolation. Enforcement differs per layer (mount, code, instruction) but the knowledge does not.

## Consequences

- The v1 risks R1 to R4 and R14 are retired.
- The whole vault can reach a cloud provider through cloud routes. The owner accepted this (RAID R18).
- Notes outside the three zones stay invisible to agents.

## Alternatives considered

- Keep the mask with a fail-closed probe ([ADR-010](0010-hiding-private-folder.md)).
- A top-level `Private/` folder that no mounted parent contains.
