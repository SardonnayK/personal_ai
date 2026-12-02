# ADR-005: n8n isolation

- **Status:** Amended by [ADR-015](0015-allowlisting-egress-proxy.md), [ADR-039](0039-vault-svc-sole-vault-gateway.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-005; v2 and v3 ADR deltas

## Context

The brief requires n8n to run offline.

## Decision

- All 12 telemetry and cloud flags off.
- An internal `n8n_net`.
- A socat edge (`n8n-proxy`) as the only published port.
- An encryption key generated before first start, an env-driven owner, and a token-protected capture webhook.

Amendments:
- v1: [ADR-015](0015-allowlisting-egress-proxy.md) adds an allowlisting egress proxy. It is deferred by [ADR-052](0052-prototype-scope-deferrals.md), so n8n stays on the internal network for the prototype.
- v2: n8n also reaches voice-agent on an internal network.
- v3 ([ADR-039](0039-vault-svc-sole-vault-gateway.md)): n8n has no vault mount and talks to vault-svc over `vault_net`. The three telemetry hook variables (`EXTERNAL_FRONTEND_HOOKS_URLS`, `N8N_DIAGNOSTICS_CONFIG_FRONTEND`, `N8N_DIAGNOSTICS_CONFIG_BACKEND`) are set to `""`, and execution data pruning is on (`EXECUTIONS_DATA_MAX_AGE=168`), because execution data holds vault text. The v3 `head_net` is gone with Hermes and DSH ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)).

## Consequences

- n8n reaches Ollama, vault-svc and voice-agent, and nothing outside.

## Alternatives considered

- A full egress toggle (`N8N_NET_INTERNAL`, superseded).
- Host firewall rules (not portable on Docker Desktop).
