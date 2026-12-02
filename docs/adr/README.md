# Architecture decision records

One file per decision, in lightweight MADR format: title, status, date, context, decision, consequences, alternatives considered. Files are named `NNNN-kebab-title.md`.

**Status values:** Accepted, Superseded by NNNN, Amended by NNNN, Proposed.

**Dates.** All dates are 2026-12-02, the date of the design documents and owner decisions that record them. The sources do not give earlier dates for the pre-v1 owner choices (Obsidian Connectors, dropping Private, no IP guard on the Project zone) or for the DTLS fix. Those ADRs say so.

**Sources, in precedence order (later overrides earlier):** v1 design (ADR-001 to 023), v2 design (024 to 034), the Hermes research overrides to v2, v3 design (035 to 045), then the owner decisions D1 to D9 (046 to 053). Committed contracts in `docs/contracts/` and research in `docs/research/` back the details. Decisions D5 (Viper writes the WP2 contracts) and D6 (commit each checked work package locally, never push) are process rules, not architecture, so they have no ADR.

**Superseded and amended ADRs stay.** Each links to the ADR that replaced or changed it, and that ADR links back.

| Number | Title | Status |
|---|---|---|
| [001](0001-ollama-tuning.md) | Ollama tuning for an 8 GB GPU | Amended by 042 |
| [002](0002-speaches-0-8-3-pin.md) | Pin Speaches 0.8.3 | Accepted |
| [003](0003-webrtc-coturn-tcp-relay.md) | WebRTC through a coturn TCP relay | Accepted |
| [004](0004-dtls-capped-at-1-2.md) | Cap aiortc DTLS at 1.2 | Accepted |
| [005](0005-n8n-isolation.md) | n8n isolation | Amended by 015, 039 |
| [006](0006-speaches-tts-service.md) | Custom Speaches TTS service | Accepted |
| [007](0007-direct-file-access-obsidian-connectors-no-mcp.md) | Obsidian Connectors skills for format knowledge; no Obsidian MCP server | Amended by 039 |
| [008](0008-vault-tree-and-idempotent-scaffold.md) | Vault tree and idempotent scaffold | Amended by 027, 030, 037 |
| [009](0009-zone-access-matrix.md) | Zone access matrix | Amended by 027, 039 |
| [010](0010-hiding-private-folder.md) | Hiding the Private folder | Superseded by 027 |
| [011](0011-personal-append-only-enforcement.md) | Personal append-only enforcement | Superseded by 028 |
| [012](0012-active-project.md) | Active project per head | Superseded by 027 |
| [013](0013-per-project-agent-state.md) | Per-project agent state | Superseded by 026 |
| [014](0014-pattern-promotion-via-proposed.md) | Pattern promotion through `_Patterns/_Proposed` | Superseded by 029 |
| [015](0015-allowlisting-egress-proxy.md) | Allowlisting egress proxy (squid) | Amended by 052 |
| [016](0016-socat-edges-per-head.md) | socat edges per head | Amended by 046 |
| [017](0017-hermes-agent-on-cloud-model.md) | Hermes Agent on a cloud model | Superseded by 046 |
| [018](0018-dsh-container.md) | DSH container | Superseded by 046 |
| [019](0019-telegram-through-n8n-long-poll.md) | Telegram through n8n long-poll | Amended by 035, 052 |
| [020](0020-private-toggle-for-local-heads.md) | Private toggle for local heads | Superseded by 027 |
| [021](0021-tailscale-documentation-only.md) | Tailscale as documentation only | Accepted |
| [022](0022-voice-tool-set-and-prompt.md) | Voice tool set and prompt | Amended by 036, 043 |
| [023](0023-whatsapp-deferred.md) | WhatsApp deferred | Accepted |
| [024](0024-agents-are-personas-heads-are-interfaces.md) | Agents are personas, heads are interfaces | Superseded by 035 |
| [025](0025-persona-contract-persona-1.md) | Persona contract `persona/1` | Superseded by 036 |
| [026](0026-per-persona-memory-layout.md) | Per-persona memory layout | Superseded by 037 |
| [027](0027-one-knowledge-base-for-all-heads.md) | One knowledge base for all heads; no Private folder | Accepted |
| [028](0028-personal-write-policy.md) | Personal write policy | Amended by 044, 047 |
| [029](0029-patterns-direct-to-project-patterns.md) | Patterns written directly to `project/_patterns`; no IP guard | Accepted |
| [030](0030-lowercase-naming-and-case-guard.md) | Lowercase naming and case guard | Accepted |
| [031](0031-voice-agent-local-persona-runtime.md) | voice-agent as local persona runtime with `/internal/turn` | Superseded by 038, 039 |
| [032](0032-hermes-profile-per-persona.md) | Hermes profile per persona | Superseded by 040 |
| [033](0033-autonomous-work-in-hermes-cron.md) | Autonomous work in Hermes cron | Superseded by 041 |
| [034](0034-inter-agent-messaging-deferred.md) | Inter-agent messaging deferred | Accepted |
| [035](0035-one-orchestrator-two-instances.md) | One orchestrator, two instances, subagents on demand | Amended by 046 |
| [036](0036-agent-1-definition-contract.md) | Definition contract `agent/1` | Amended by 047, 048, 049, 050, 051 |
| [037](0037-memory-log-consolidated-memory-shared-user.md) | Memory as a conversation log, consolidated `memory.md` and shared `user.md` | Amended by 048 |
| [038](0038-n8n-runner-orchestrator-and-run-subagent.md) | n8n runner: orchestrator workflow and a generic run-subagent workflow | Proposed |
| [039](0039-vault-svc-sole-vault-gateway.md) | vault-svc as the sole vault gateway | Accepted |
| [040](0040-hermes-mcp-relay-head.md) | Hermes as an MCP relay head | Superseded by 046 |
| [041](0041-scheduling-in-n8n.md) | Scheduling in n8n from vault-defined schedules | Amended by 052 |
| [042](0042-gpu-one-resident-local-model.md) | GPU: one resident local model | Amended by 052 |
| [043](0043-voice-delegation-async.md) | Voice delegation is asynchronous | Amended by 051 |
| [044](0044-subagents-propose-edits-to-human-notes.md) | Subagents propose edits to human notes | Amended by 047 |
| [045](0045-conversation-memory-in-vault-log.md) | Conversation memory in a vault log | Proposed |
| [046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md) | Hermes and DSH dropped; the n8n chat page is the web head | Accepted |
| [047](0047-scoped-write-grants.md) | Scoped write grants for editing a named human note | Accepted |
| [048](0048-agent-folders-memory-injection-consolidate-all.md) | Per-agent folders, memory injection and consolidation for every agent | Accepted |
| [049](0049-four-seed-agents-and-cloud-fallback.md) | Four seed agents and the cloud-to-local fallback | Accepted |
| [050](0050-search-backend-seam.md) | Search backend seam; keyword now, embeddings later | Accepted |
| [051](0051-voice-pending-results-delivery.md) | Voice delivers background results through a pending-results queue | Accepted |
| [052](0052-prototype-scope-deferrals.md) | Prototype scope; squid and Telegram deferred | Accepted |
| [053](0053-credential-dependent-routes-untested.md) | Build credential-dependent features, skip their live checks | Accepted |
