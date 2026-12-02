# ADR-046: Hermes and DSH dropped; the n8n chat page is the web head

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D1 (`v3-user-decisions.md`); `docs/contracts/agent-v1.md`; `docs/contracts/run-subagent.md`
- **Supersedes:** [ADR-017](0017-hermes-agent-on-cloud-model.md), [ADR-018](0018-dsh-container.md), [ADR-040](0040-hermes-mcp-relay-head.md)
- **Amends:** [ADR-016](0016-socat-edges-per-head.md), [ADR-035](0035-one-orchestrator-two-instances.md)

## Context

v3 kept Hermes and DSH as thin relay heads (Phase C), each costing a cloud LLM call per turn, an MCP path with unverified assumptions (U6, U7, U8) and extra containers. v3 named n8n's built-in Chat Trigger hosted chat page as the fallback web head.

## Decision

- Hermes and DSH are dropped. Remove WP8 (Hermes relay) and WP9 (DSH relay).
- Remove the `hermes` and `dsh` services and profiles, `head_net`, the Hermes MCP path (the `mcp-orchestrator` workflow), and the assumptions U6, U7 and U8.
- The desktop text head is n8n's built-in Chat Trigger hosted chat page, wired to the `orchestrator` workflow and behind auth. The authentication mechanism is not specified in the sources.
- The mobile path is the same chat page over Tailscale, optional and documented ([ADR-021](0021-tailscale-documentation-only.md)).
- Telegram comes later ([ADR-052](0052-prototype-scope-deferrals.md)).
- Heads are now voice, the n8n chat page, and Telegram once it exists. Chat session ids are `chat:<n8n session id>`.

## Consequences

- No Hermes or DSH containers, edges, volumes or relay skills. `n8n-proxy` remains and publishes the chat page.
- Retired in the RAID log: R5, R8, R9, R16, R33, I1, A3, A4, A5, U6, U7, U8.
- The chat page is one of the heads that raises pending results ([ADR-051](0051-voice-pending-results-delivery.md)).
- The v1 requirement for a 64k-context cloud model came from Hermes. A cloud provider is still needed for cloud routes (RAID D1).

## Alternatives considered

- Keep thin relay heads in Phase C, after voice and Telegram are proven (the v3 recommendation).
