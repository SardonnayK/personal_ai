# ADR-052: Prototype scope; squid and Telegram deferred

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D9 (`v3-user-decisions.md`)
- **Amends:** [ADR-015](0015-allowlisting-egress-proxy.md), [ADR-019](0019-telegram-through-n8n-long-poll.md), [ADR-041](0041-scheduling-in-n8n.md), [ADR-042](0042-gpu-one-resident-local-model.md)

## Context

The owner runs `docker compose` on the target machine (Windows, Docker Desktop on WSL2, RTX 2080 Super with 8 GB) tomorrow and needs a working prototype. Fine-tuning comes later.

## Decision

In scope:
- voice: the orchestrator, subagent delegation and D8 result delivery ([ADR-051](0051-voice-pending-results-delivery.md));
- the n8n chat page, the `orchestrator` and `run-subagent` workflows, and `capture-note`;
- vault-svc;
- the vault scaffold;
- one setup entry point plus `doctor.sh`;
- a README quickstart.

Deferred, with each design seam kept:
- the squid egress proxy. With no Telegram and no cloud credentials nothing needs egress, so n8n stays on the internal network;
- the Telegram workflows, built only if time allows, otherwise left as templates;
- the scheduler and nightly consolidate, built if cheap and not a blocker;
- WP0b-target, the voice latency test, which the owner runs tomorrow;
- the embed search backend ([ADR-050](0050-search-backend-seam.md)).

Every work package must leave `docker compose up` working, so the baseline voice path never breaks.

## Consequences

- Cloud routes cannot be exercised ([ADR-053](0053-credential-dependent-routes-untested.md)).
- Final `.env` values for `LOCAL_MODEL` and `NUM_PARALLEL` wait for the owner's WP0b-target run.
- Nothing has yet run on the target GPU (RAID R37).

## Alternatives considered

- Full v3 scope for the first run (not reachable by the deadline).
