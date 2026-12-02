# ADR-028: Personal write policy

- **Status:** Amended by [ADR-044](0044-subagents-propose-edits-to-human-notes.md), [ADR-047](0047-scoped-write-grants.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-028; v3 ADR delta
- **Supersedes:** [ADR-011](0011-personal-append-only-enforcement.md)

## Context

The v1 "append under a heading" rule could not be enforced outside voice code.

## Decision

- `personal/daily/` is agent-owned and append-only: `- HH:mm · <agent> (<source>): <event> [[link]]`.
- `personal/inbox/` is for captures.
- The user's request is the permission to touch an existing note.
- The voice runtime asks for a confirm token before appending to an existing human note. `confirm_write` succeeds only after a new user turn matching an affirmative pattern (`yes|yeah|yep|sure|do it|go ahead|confirm|please do`). Tokens expire after 3 turns.

v3 made the confirm rule uniform across heads, enforced in vault-svc.

## Consequences

- One extra spoken round-trip when changing an existing note, in exchange for code-enforced protection instead of an 8B model's judgement.
- Subagent edits are covered by [ADR-044](0044-subagents-propose-edits-to-human-notes.md) and [ADR-047](0047-scoped-write-grants.md).

## Alternatives considered

- Trust the model or skill only.
