# ADR-024: Agents are personas, heads are interfaces

- **Status:** Superseded by [ADR-035](0035-one-orchestrator-two-instances.md)
- **Date:** 2026-12-02
- **Source:** v2 design ADR-024; v3 ADR delta

## Context

v1 treated each interface (Hermes, DSH, voice) as an agent.

## Decision

An agent is a named persona stored in the vault. A head is an interface (voice, Telegram, Hermes UI, DSH, later WhatsApp). Any head can run any persona that lists it in `heads:`. Runtime model B: each head loads the definition and runs it on its own runtime.

## Consequences

- Superseded by v3: the user talks to one orchestrator, and subagents run on demand ([ADR-035](0035-one-orchestrator-two-instances.md)). Heads no longer pick personas.

## Alternatives considered

- Option A: Hermes runs every persona and the heads proxy to it. Rejected in v2: voice would go to the cloud, and the Hermes API was unverified.
