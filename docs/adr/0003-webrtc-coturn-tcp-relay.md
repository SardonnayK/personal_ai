# ADR-003: WebRTC through a coturn TCP relay

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v1 design ADR-003; kept in v2 and v3

## Context

aiortc in Docker Desktop sees only container addresses, and Docker Desktop cannot publish a UDP port range.

## Decision

- coturn 4.19.2 on TCP 3478 only, with relay-only ICE.
- A `turn.localhost` alias: loopback in browsers, coturn on `agent_net`.
- Peer IPs locked to coturn itself. No STUN. No TLS on loopback.

## Consequences

- A WebRTC test passes on this setup.
- Remote use needs TLS or Tailscale Serve, and a browser-facing ICE list ([ADR-021](0021-tailscale-documentation-only.md)).

## Alternatives considered

- Host networking (opt-in, Windows caveats).
- Native WSL mirrored mode.
- A public STUN server (leaks to Google).
