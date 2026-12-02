# ADR-035: One orchestrator, two instances, subagents on demand

- **Status:** Amended by [ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-035 (user decision)
- **Supersedes:** [ADR-024](0024-agents-are-personas-heads-are-interfaces.md)

## Context

v2 let each head run any persona and switch between them. The owner wants to talk to one agent.

## Decision

- The user talks to one orchestrator, `sol`. It runs as two instances from one definition (`machine/agents/sol/agent.md`) and one memory: a text instance (the n8n `orchestrator` workflow) and a voice instance (the Pipecat voice-agent on the local model).
- Subagents (`role: subagent`) are spun up on demand by either instance through the shared n8n `run-subagent` workflow, called with `{agent, task}`.
- Text delegation is synchronous. Voice delegation is asynchronous ([ADR-043](0043-voice-delegation-async.md), [ADR-051](0051-voice-pending-results-delivery.md)).
- No persona roster, `heads:` or `default_for`, `switch_agent` or Telegram `/agent`.

## Consequences

- v3 named Telegram, DSH and Hermes as entry points to the text instance. Owner decision D1 removes DSH and Hermes and makes the n8n chat page the web head ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)). Telegram stays an entry point once it exists.

## Alternatives considered

- Personas per head ([ADR-024](0024-agents-are-personas-heads-are-interfaces.md)).
