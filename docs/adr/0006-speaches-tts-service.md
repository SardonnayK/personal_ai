# ADR-006: Custom Speaches TTS service

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v1 design ADR-006 (optional; the design allows merging it into ADR-002); kept in v2 and v3

## Context

Pipecat's `OpenAITTSService` rejects Kokoro voices.

## Decision

The voice agent uses its own Speaches TTS service (`tts.py`). It is kept through every redesign.

## Consequences

- Kokoro voices work through Speaches 0.8.3 ([ADR-002](0002-speaches-0-8-3-pin.md)).
- The orchestrator definition can name a Kokoro `tts_voice` ([ADR-036](0036-agent-1-definition-contract.md)).

## Alternatives considered

- Use `OpenAITTSService` as is (rejects Kokoro voices).
