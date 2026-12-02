# ADR-019: Telegram through n8n long-poll

- **Status:** Amended by [ADR-035](0035-one-orchestrator-two-instances.md), [ADR-052](0052-prototype-scope-deferrals.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-019; v2 and v3 ADR deltas; owner decision D9

## Context

The built-in n8n Telegram Trigger is webhook-only (`setWebhook`, no `getUpdates`) and would need public HTTPS.

## Decision

A Schedule trigger plus `getUpdates`, split into `telegram-poll` and `telegram-handle` workflows. An allowed-chat list filters before any action. The bot token is rendered into the workflow at import time, because the `telegramApi` credential keeps the token in the URL path and env access in expressions is blocked.

v2: chat is handled by the local persona runtime. v3 ([ADR-035](0035-one-orchestrator-two-instances.md)): messages route to the n8n orchestrator, with `/note` and `@<name>` shortcuts.

## Consequences

- The token is plaintext in the n8n database volume.
- Amended by D9 ([ADR-052](0052-prototype-scope-deferrals.md)): the workflows are built only if time allows and otherwise stay as templates. There are no Telegram credentials yet. The live check is skipped and marked "untested, needs credentials" ([ADR-053](0053-credential-dependent-routes-untested.md)).

## Alternatives considered

- The webhook Trigger (needs public HTTPS).
- The Hermes Telegram bridge (cloud model; Hermes is dropped).
