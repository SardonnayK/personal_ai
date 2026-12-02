# ADR-047: Scoped write grants for editing a named human note

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D2; `docs/contracts/run-subagent.md` (grant fields); `docs/contracts/agent-v1.md` section 8
- **Amends:** [ADR-044](0044-subagents-propose-edits-to-human-notes.md), [ADR-028](0028-personal-write-policy.md), [ADR-036](0036-agent-1-definition-contract.md)

## Context

[ADR-044](0044-subagents-propose-edits-to-human-notes.md) made subagents propose-only for existing human notes (Atlas open question Q2). The owner decided subagents may edit an existing human note when the user's own request names that note.

## Decision

- The orchestrator passes the user's request along as an explicit, scoped write grant (`edit_paths`, at most 5, through `delegate`).
- vault-svc issues the grant (`POST /grants`, system scope), ties it to the user turn, and limits it to the named paths. It expires after 30 minutes and is revoked when the job ends, on success or error.
- vault-svc refuses with `422 grant_denied` if a path is not an existing `personal/**` note named in that user turn. The job then runs without edit rights.
- Readers never get grants.
- Anything the user did not ask for becomes a suggestion note in `personal/inbox/` (`type: suggestion`).
- `write_note(..., mode="replace")` is accepted on a granted path and inside the agent's own folder, never on any other existing note.

## Consequences

- Propose-only stays the default for any note not named by the user.
- A granted job can rewrite the named note. The blast radius is bounded by the path list, the turn and the TTL (RAID R20).
- The orchestrator's own rule is unchanged: append after `confirm_write`, never replace.

## Alternatives considered

- Keep propose-only ([ADR-044](0044-subagents-propose-edits-to-human-notes.md)).
- Allow subagent edits without a grant (no tie to a user turn).
