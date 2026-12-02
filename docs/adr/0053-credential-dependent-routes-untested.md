# ADR-053: Build credential-dependent features, skip their live checks

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D7

## Context

There are no Telegram credentials and no cloud LLM credentials yet.

## Decision

Build the Telegram workflows and the cloud routes anyway. Skip their live checks and mark them "untested, needs credentials".

## Consequences

- With no cloud provider, `cloud` and `auto` routes fall back to local ([ADR-049](0049-four-seed-agents-and-cloud-fallback.md)).
- Assumptions that need credentials or the deferred proxy (U11) stay open in the RAID log.
- The owner must supply a Telegram bot token and chat id, and a cloud LLM provider, before those paths can be verified (RAID D1, D2, D8).

## Alternatives considered

- Wait for credentials before building (blocks the prototype).
