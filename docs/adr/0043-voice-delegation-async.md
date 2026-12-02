# ADR-043: Voice delegation is asynchronous

- **Status:** Amended by [ADR-051](0051-voice-pending-results-delivery.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-043 (Proposed in v3); owner decisions D7, D8

## Context

A subagent job can take longer than a voice turn can wait.

## Decision

`delegate` generates a `job_id` and POSTs to the n8n `run-subagent` webhook, which answers 202. The voice-agent speaks a canned "On it." through a `TTSSpeakFrame` with `run_llm=False`, which saves one LLM pass (assumption U9). The result returns to the voice-agent on a callback.

v3 then spoke the result at the next idle gap and used a Telegram message as the fallback delivery.

## Consequences

- Amended by D8 ([ADR-051](0051-voice-pending-results-delivery.md)): a pending-results queue replaces speaking at the next idle gap, which is now only the fallback.
- The Telegram fallback delivery is gone until Telegram exists (D7, D8).

## Alternatives considered

- Synchronous delegation on voice (stalls the call).
