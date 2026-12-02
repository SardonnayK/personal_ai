# ADR-051: Voice delivers background results through a pending-results queue

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D8; `docs/contracts/run-subagent.md` (Delivery); `docs/contracts/agent-v1.md` section 6
- **Amends:** [ADR-043](0043-voice-delegation-async.md), [ADR-036](0036-agent-1-definition-contract.md)

## Context

v3 spoke a finished result at the next idle gap (no bot speech and no VAD speech for 1.5 seconds), with a Telegram message as the fallback. That could interrupt the user's thread, and a hang-up lost the result.

## Decision

D8 replaces the v3 rule. The idle-gap rule is now only the fallback.

- **Queue.** A finished subagent result goes into a pending-results queue in vault-svc, not straight into speech. It survives a hang-up or restart.
- **Natural transition.** While a result is pending, every orchestrator turn includes a "pending results" block: one line per result with agent, task and a one-line summary (at most 3 lines, about 120 tokens). The model may bring a result up when the conversation touches it or offers a transition. It must not interrupt the user's current thread.
- **Lull.** If the conversation has moved on, the voice agent waits for a lull before raising the result. A lull is a silence after the bot finishes speaking with no user speech. The threshold is configurable. The oldest pending result goes first, one per lull.
- **Delivered.** A result counts as delivered once the model has mentioned it, detected by an end-of-reply marker `[delivered:<job_id>]` that the head strips before calling `POST /pending/{job_id}/delivered`. It stays pending until then.
- **Next session.** Undelivered results carry over and are raised at the first lull, on voice or on the text heads. The n8n chat page is one of those heads.
- **Log.** Every result is also logged to `personal/daily/` when it lands.
- **No Telegram fallback** until Telegram exists ([ADR-052](0052-prototype-scope-deferrals.md)). `JOB_FALLBACK_DELIVERY` is not used.
- The callback from `run-subagent` is only a nudge: it tells a live voice session to re-read the pending block and start its lull timer.

## Consequences

- The durable record is the vault-svc queue. This mitigates the lost-result risk (RAID R30).
- The model can forget the marker. The result then stays pending and is raised again.
- Assumption U9 (`run_llm=False` plus `TTSSpeakFrame`, and idle injection) still matters for the lull step.

## Alternatives considered

- Speak at the next idle gap (v3), now the fallback.
- Telegram message as fallback delivery (no credentials; deferred).
