# ADR-023: WhatsApp deferred

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v1 design ADR-023; kept in v2 and v3

## Context

WhatsApp is the owner's preferred interface, but no bridge is chosen.

## Decision

No bridge now. The preference is recorded as dependency D3 in the RAID log.

## Consequences

- A later bridge choice needs an egress allowlist entry ([ADR-015](0015-allowlisting-egress-proxy.md)).

## Alternatives considered

- The Hermes Baileys bridge (account-ban risk, cloud model; Hermes is dropped).
