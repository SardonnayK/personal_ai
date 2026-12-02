# ADR-049: Four seed agents and the cloud-to-local fallback

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D3; `docs/contracts/agent-v1.md` section 4; commit 8e858b5 ("lowercase vault scaffold with four seed agents")
- **Amends:** [ADR-036](0036-agent-1-definition-contract.md)

## Context

v3 proposed `sol` and `scribe` as the minimum roster, with `scout` and `kit` optional (open question Q3 recommended `scribe` and `scout` now, `kit` later). There is no cloud provider configured yet.

## Decision

Seed all four agents now:

| Agent | Role | Profile | `model_hint` |
|---|---|---|---|
| `sol` | orchestrator | orchestrator | local |
| `scribe` | subagent (writer) | writer | auto |
| `scout` | subagent (reader) | reader | auto |
| `kit` | subagent (writer) | writer | cloud |

With no cloud provider configured (`CLOUD_ENABLED=false` or `CLOUD_MODEL` unset), any `cloud` or `auto` route falls back to `local`. The fallback applies to explicit `cloud` and to `auto` alike. It is silent to the model and recorded in the job result (`route`, `fallback: true`).

## Consequences

- Until cloud credentials exist ([ADR-053](0053-credential-dependent-routes-untested.md)), every route is local, including `kit`.
- A cloud-hinted agent's body is truncated to 1,200 tokens on a local route, with a `[truncated]` marker.

## Alternatives considered

- `sol` and `scribe` only, or `scribe` and `scout` now with `kit` later (the v3 recommendations).
