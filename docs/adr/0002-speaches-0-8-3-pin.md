# ADR-002: Pin Speaches 0.8.3

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v1 design ADR-002; kept in v2 and v3

## Context

The `latest-cuda` Speaches image is stale (0.8.1). Version 0.9.0 is a release candidate.

## Decision

Use `0.8.3-cuda-12.6.3`. `WHISPER__TTL` governs both models. A custom Speaches TTS service is used because `OpenAITTSService` rejects Kokoro voices (see [ADR-006](0006-speaches-tts-service.md)).

## Consequences

- No `PRELOAD_MODELS`. Setup downloads models through the API.

## Alternatives considered

- `0.9.0-rc.3`: preload and newer, but pre-release.
- CUDA 12.9 images: need a newer driver.
