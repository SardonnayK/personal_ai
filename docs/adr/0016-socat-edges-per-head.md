# ADR-016: socat edges per head

- **Status:** Amended by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-016; v2 and v3 ADR deltas

## Context

Internal Docker networks cannot publish ports.

## Decision

`hermes-edge` and `dsh-edge` (socat forwarders) alongside the existing `n8n-proxy`.

## Consequences

- Amended by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md): the Hermes and DSH edges go away with those services. `n8n-proxy` stays and publishes the n8n chat page.

## Alternatives considered

- One multi-port edge (couples profiles).
- A reverse-proxy squid (complex).
