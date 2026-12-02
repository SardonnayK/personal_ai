# ADR-045: Conversation memory in a vault log

- **Status:** Proposed
- **Date:** 2026-12-02
- **Source:** v3 design ADR-045 and section 3.5

## Context

Voice, the chat page and later Telegram must feel like one conversation. Pipecat's context only lasts for a live voice session.

## Decision

The conversation lives in `machine/agents/sol/log/yyyy-mm-dd.md`, one line per turn (`- HH:mm:ss · <head> · <role>: <text>`, newlines become ` ⏎`, capped at 1,000 characters per line). vault-svc `/turns` is the only writer. The prompt endpoint injects the tail up to the instance budget. Cross-head lines arriving mid-voice-session appear at the next session. This is accepted as low impact.

## Consequences

- Plain-text transcripts sit in the vault (RAID R31).
- Consolidation prioritises `remember ...` lines ([ADR-037](0037-memory-log-consolidated-memory-shared-user.md)).
- Per D8, job lines for still-pending results are left out of the log tail ([ADR-051](0051-voice-pending-results-delivery.md)).

## Alternatives considered

- n8n Simple Memory (lost on restart, keyed per workflow).
- Postgres or Redis (a new stateful service and a second source of truth).
