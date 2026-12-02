# ADR-015: Allowlisting egress proxy (squid)

- **Status:** Amended by [ADR-052](0052-prototype-scope-deferrals.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-015; v2 and v3 ADR deltas; owner decision D9

## Context

Containers that must reach the internet (n8n for Telegram, Hermes and DSH for providers) should reach only named hosts. Internal Docker networks cannot publish ports, and the old `N8N_NET_INTERNAL` toggle was all-or-nothing.

## Decision

Squid `7.2-26.04_stable` with source-subnet ACLs, CONNECT on port 443 only, `dstdomain -n`, no TLS interception. n8n gets `api.telegram.org`, Hermes got the provider host, DSH got nothing unless in cloud mode. Internal networks everywhere. Replaces `N8N_NET_INTERNAL`. Pin by full digest.

v2 added the `n8n_net` to voice-agent hop. v3 adds the cloud LLM host to the n8n allowlist.

## Consequences

- Fixed subnets in compose `ipam` and `squid.conf`; one network recreate.
- Residual risk accepted: domain fronting through CDN-fronted providers.
- Amended by D9 ([ADR-052](0052-prototype-scope-deferrals.md)): the proxy is deferred for the prototype. With no Telegram and no cloud credentials nothing needs egress, so n8n stays on the internal network. The design seam is kept. The Hermes and DSH allowlist entries are gone ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)).

## Alternatives considered

- tinyproxy (no per-client ACLs).
- smokescreen (no official image).
- Full egress.
