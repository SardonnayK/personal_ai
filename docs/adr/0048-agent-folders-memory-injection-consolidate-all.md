# ADR-048: Per-agent folders, memory injection and consolidation for every agent

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D2; `docs/contracts/agent-v1.md` sections 1, 6 and 7
- **Amends:** [ADR-037](0037-memory-log-consolidated-memory-shared-user.md), [ADR-036](0036-agent-1-definition-contract.md)

## Context

v3 gave `sol` a log and memory, and ran consolidation only for `sol`. Subagents started each job with no knowledge of earlier jobs.

## Decision

- Every subagent has its own folder `machine/agents/<name>/` with `index.md`, `memory.md` and `journal/`.
- When a subagent spins up, `run-subagent` injects that agent's `memory.md` and `index.md` into its prompt, so it has its previous knowledge. The committed contract caps `memory.md` at 2,200 characters (550 tokens) and `index.md` at 1,500 characters (375 tokens).
- A subagent may write its own folder: its journal and its own notes (`journal/`, `notes/`, `index.md`, `agent.proposed.md` in the committed contract). It writes neither `memory.md` nor `agent.md`, and never another agent's folder.
- The nightly `consolidate` workflow runs for every enabled agent, not just `sol`. The workflow, not an LLM tool, writes `memory.md`.

## Consequences

- Subagent prompts are larger. The subagent fixed budget is about 3.9k tokens in the contract, up from about 3.5k in v3.
- Consolidation costs one `scribe` job per agent per night, on cloud if available, else local.
- The scheduler and consolidate are not prototype blockers ([ADR-052](0052-prototype-scope-deferrals.md)).

## Alternatives considered

- Consolidate `sol` only (the v3 design).
- Let subagents write their own `memory.md` (rejected by D2).
