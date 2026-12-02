# ADR-018: DSH container

- **Status:** Superseded by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-018; v2 and v3 ADR deltas; owner decision D1

## Context

DSH (DeepSeek Harness, `@deepseek-ai/dsh`) was chosen as a second text head.

## Decision

Own Node 24 image, exact pin (`0.2.2-rc.5`) plus lockfile, bind to the container IP with trusted hosts, local Ollama by default with a cloud fallback and a Private guard, read-only skills at `~/.agents/skills`. v2: no Private guard, generated persona skills. v3: a relay skill with no vault mount.

## Consequences

- Preview-release breakage risk; the 8k-context verdict was to come from measurement.
- Superseded by owner decision D1: DSH is dropped.

## Alternatives considered

- `npx` at runtime (needs npm egress).
- Building from source with pnpm.
