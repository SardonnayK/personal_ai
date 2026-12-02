# ADR-021: Tailscale as documentation only

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v1 design ADR-021; kept in v2 and v3; owner decision D1

## Context

The owner may want remote and mobile access. `BIND_ADDR=127.0.0.1` keeps every published port on loopback.

## Decision

Tailscale is an optional Windows host app, documented only. Prefer Tailscale Serve over changing `BIND_ADDR`. The README lists what must change if `BIND_ADDR` leaves loopback: Ollama and Speaches are unauthenticated, browsers need HTTPS for the microphone, `turn.localhost` needs a browser-facing ICE list, TURN credentials are handed out by `/start`, and n8n needs HTTPS or `N8N_SECURE_COOKIE=false`.

Owner decision D1 makes the mobile path the n8n chat page over Tailscale, still optional and documented ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)).

## Consequences

- A Tailscale account is required if used (dependency D6 in the RAID log).
- Tailscale Serve TCP forwarding on Windows is unverified (assumption A8).

## Alternatives considered

- A Tailscale sidecar container.
- LAN exposure with TLS.
