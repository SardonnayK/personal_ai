# n8n as the orchestrator runner: feasibility

Accessed 2026-12-02. Pinned image: `docker.n8n.io/n8nio/n8n:${N8N_IMAGE_TAG:-3.4.2}` (docker-compose.yml, `n8n` service). Hermes target: `nousresearch/hermes-agent:v0.23.6`.

Evidence types, in order of weight:

- **Source @3.4.2:** n8n source read at git tag `n8n@3.4.2` (commit `cb7e8945`, 2026-12-02).
- **Docs (latest):** docs.n8n.io pages. They are not version-pinned; "latest" at access time.
- **Community:** forum threads. These are reports, not primary sources.

Anything not confirmed from a primary source is marked UNVERIFIED.

## Summary

| # | Question | Answer | Status |
|---|----------|--------|--------|
| 1 | Agent nodes | Ollama tool calling is supported by the node. Small models fail often in community reports. Agent-as-tool exists. A subagent name cannot be a runtime parameter. | VERIFIED (mechanism); `hermes3:8b` reliability UNVERIFIED |
| 2 | Dynamic definitions | System message can take an expression, so a file read can feed it. Toolset is fixed on the canvas. Vault path limits do not match the compose file. | VERIFIED (limits); expression end-to-end UNVERIFIED |
| 3 | Interfaces | Streaming over webhook works. No native OpenAI-compatible endpoint. MCP Server Trigger exposes tools only. Latency has no primary figure. | Streaming and MCP VERIFIED; latency and OpenAI shim UNVERIFIED |
| 4 | Memory | Simple Memory is RAM only and lost on restart. Postgres and Redis need extra services, which compose does not have. | VERIFIED |
| 5 | Concurrency | Regular mode is unlimited by default. Tool calls inside one agent run sequentially (source reading). | VERIFIED; sequential tool calls inferred from source |
| 6 | Hermes subagents | `delegate_task` exists. No per-call system prompt or role. | VERIFIED |
| 7 | Telemetry | No AI/LangChain/MCP node needs an n8n cloud service. Compose flags cover the documented phone-home paths. | VERIFIED for nodes; full egress audit UNVERIFIED |

## 1. Agent nodes

**Tool calling with Ollama.**
- The Ollama Chat Model node wraps LangChain's `ChatOllama` (`nodes/llms/LMChatOllama/N8nChatOllama.ts`, source @3.4.2).
- The AI Agent node is always a Tools Agent. The agent-type setting has been deprecated since 1.82.0 (Docs: AI Agent node).
- The Tools Agent page lists only cloud models as supported chat models and does not mention Ollama.
- The Ollama Chat Model docs page lists only Llama 2 variants and says nothing on tool calling. Treat it as stale.

**Known issues with small local models (Community only, no primary source).**
- n8n 2.10.3, four tools in one agent: the first tool ran, then the model printed "Calling agent_api with input" as plain text. `qwen2.5:7b`, `qwen2.5:14b`, `llama3.1:8b`, `mistral:7b` and `mistral-small:24b` failed. `qwen3:8b` worked, per one reply.
- A second thread reports tool-call JSON emitted as plain text in about 9 of 10 runs with MCP tools on `qwen3.5`, `gemma4` and others.
- Suggested mitigations in the threads, untested by n8n: fewer tools per agent, one tool per sub-agent, short system prompts, small tool outputs.
- `hermes3:8b` appears in neither thread. Its behaviour in n8n is UNVERIFIED.

**Context.**
- The Ollama node exposes a Context Length option (`numCtx`, default shown as 2048) and a Keep Alive option (default `5m`) in `LMOllama/description.ts`.
- Whether n8n sends `num_ctx` when the option is not added is UNVERIFIED. If it does, it would override the server-side `OLLAMA_CONTEXT_LENGTH=8192`.

**Multi-agent orchestration.**
- The AI Agent Tool node lets a root-level agent call other agents as tools, with nesting. Parameters: Description, Prompt, optional output parser, optional fallback model, and the same options as the agent (System Message, Max Iterations, Batch Processing). Docs: AI Agent Tool.
- The Call n8n Workflow Tool runs another workflow. The model can fill each input through "Let the model define this parameter" or `$fromAI(key, description, type, default)`. The Database source needs the sub-workflow published. Docs: Call n8n Workflow Tool; use-ai-for-parameters.
- `$fromAI` works only on tools attached to the Tools Agent, not on the Code tool.

**Can the subagent name be a runtime parameter?**
- No, not for AI Agent Tool. The tool name is derived from the node name (`nodeNameToToolName(node)` in `create-node-as-tool.ts`, source @3.4.2). Each subagent is one canvas node with its own sub-nodes.
- Possible workaround: one Call n8n Workflow Tool with an `agent_name` field filled by `$fromAI`. The sub-workflow would then read the vault file. This is a pattern, not a documented feature. Whether the Workflow ID field itself accepts an expression is UNVERIFIED.
- The sub-workflow needs its own agent node with a fixed toolset (see section 2).

## 2. Dynamic definitions

**System message.**
- The System Message option is a plain `string` property with no `noDataExpression` flag (`agents/ToolsAgent/options.ts`, source @3.4.2). n8n string parameters take expressions unless flagged.
- Feeding it from an upstream node therefore looks supported. No doc page states this and I did not run it. Mark end-to-end behaviour UNVERIFIED.
- Expressions in sub-nodes (chat model, memory, tools) always resolve against the first input item (Docs: Ollama Chat Model, common issues).

**Reading the file.**
- Read/Write Files from Disk returns binary. Extract From File (operation Extract From Text File) turns it into text in a field you name (Docs: Read/Write Files; Extract From File).
- A glob in the file selector can read several files (`*`, `**`, `?`, `[]`).

**Model.**
- The Ollama model parameter is an `options` list loaded from the server (`LMOllama/description.ts`). Whether an expression can set it is UNVERIFIED.

**Toolset.**
- Tools are sub-nodes wired on the canvas. I found no documented way to attach or detach tools at runtime from a file. A frontmatter `tools:` list would need either one workflow per toolset, or one agent with every tool plus a prompt rule. Both cost context on an 8k model.

**File access limits.**
- The restriction applies only to the Read/Write Files and Read Binary Files nodes. Paths are resolved with `realpath`. Multiple paths use `;`. Default is `~/.n8n-files` (security.config.ts, source @3.4.2; Docs: Read/Write Files; security env vars).
- Symlinked path components are rejected (`assertNoSymlinkInPath`, `file-system-helper-functions.ts`). Do not symlink agent folders into the allowed path.
- `N8N_BLOCK_FILE_PATTERNS` blocks any path containing `.git` by default. A vault under git still reads fine unless the path includes a `.git` component.
- Mismatch with the compose file: docker-compose.yml sets `N8N_RESTRICT_FILE_ACCESS_TO: "/vault/AI Inbox"`, not the vault. Reads of `/vault/machine/agents/<name>/agent.md` would be refused. Use `/vault/machine/agents;/vault/AI Inbox` or similar.
- The vault is mounted read-only except `AI Inbox`, which suits read-only agent definitions.

## 3. Calling from interfaces

**Latency.**
- No primary source gives webhook or agent overhead figures. UNVERIFIED.
- What the stack implies (inference, not measured): Ollama runs `OLLAMA_NUM_PARALLEL=1`, so each model call queues behind the previous one. An orchestrator that delegates costs at least two sequential model calls plus tool-schema prompt processing on each. The n8n webhook hop itself is likely small next to that. It needs measuring.

**Token streaming over a webhook.**
- Set the Webhook (or Chat Trigger) Response Mode to Streaming. The AI Agent node streams by default in that case and can be switched off in its options. At least one node must stream or nothing is sent (Docs: stream real-time responses; Webhook node).
- In source, agent streaming needs node typeVersion 2.1 or higher and a streaming-capable context (`runAgent.ts`, source @3.4.2).
- Wire format, from a forum report on 1.123.0 (Community): separate JSON objects with `type` of `begin`, `item` and `end`, each with metadata. This is not OpenAI SSE. The same report says Respond to Webhook sent the whole message as a single `item`. A forum answer suggests the AI Agent must be the node that streams.
- Behind proxies, the compose socat forwarder is plain TCP, so it does not buffer. Docs for the MCP trigger say to disable buffering on nginx-style proxies.
- Model-stream stall limits exist: 90 s idle and 3 min to first output by default (`N8N_AI_MODEL_STREAM_IDLE_TIMEOUT_MS`, `N8N_AI_MODEL_STREAM_FIRST_OUTPUT_TIMEOUT_MS`, `ai.config.ts`).

**OpenAI-compatible endpoint.**
- No native node or setting found in docs or source. UNVERIFIED that none exists in a newer release. A November 2025 community request asks for one.
- Documented-by-community pattern: webhook workflows that emulate `/v1/chat/completions`, such as n8n templates 9438 and 16553. I did not read their code. Chunk format and tool-call handling are UNVERIFIED.
- Pipecat would need either that shim, or a small custom LLM service class that reads the n8n stream format above. Writing the shim is code and outside this research.

**MCP Server Trigger.**
- n8n acts as an MCP server over SSE and streamable HTTP, not stdio. Auth: none, bearer, header, or n8n User Auth (OAuth2, node v2+). It only connects to tool nodes. The Custom n8n Workflow Tool exposes a workflow. Production URL needs the workflow published (Docs: MCP Server Trigger).
- It is a tool surface, not a chat entry point. Each call runs a workflow and returns a result. It does not stream tokens and it cannot run the orchestrator agent as a conversation by itself, unless a workflow tool wraps the agent. Wrapping is UNVERIFIED.
- With multiple webhook replicas, `/mcp*` must go to one replica. Not relevant for a single container.

**MCP Client Tool.**
- Attaches to an agent and connects to external MCP servers. The doc page describes an SSE endpoint, auth by bearer, header, multiple headers or OAuth2, and a Tools to Include filter. The page does not mention streamable HTTP. UNVERIFIED for HTTP transport (Docs: MCP Client Tool).
- n8n has no egress in this compose. An MCP server on `agent_net` would be unreachable unless it joins `n8n_net`.

**Hermes Agent or DSH calling the orchestrator via MCP.**
- Hermes reads `mcp_servers` in `~/.hermes/config.yaml`. Remote servers use `url` plus `headers`, with streamable HTTP and a `transport: sse` fallback. Tools register as `mcp_<server>_<tool>` (Hermes docs: MCP). So Hermes can call an n8n MCP Server Trigger URL.
- DSH: no documentation in scope. UNVERIFIED.
- Hermes's own API server is OpenAI-compatible with SSE streaming (`/v1/chat/completions`, `/v1/runs`). Pipecat can use it directly as its LLM without n8n (Hermes docs: API server).

## 4. Memory

- **Simple Memory (Window Buffer):** an in-process `Map` keyed `workflowId__sessionId`. Nothing is written to disk. It is lost on restart. Idle entries older than 1 hour are cleared on next access. The node warns it is not compatible with queue mode (`MemoryBufferWindow.node.ts`, source @3.4.2; Docs: Simple Memory).
- **Postgres Chat Memory:** table `n8n_chat_histories` by default, created if missing. Needs a Postgres credential (`MemoryPostgresChat.node.ts`; Docs: Postgres Chat Memory).
- **Redis Chat Memory:** optional Session TTL in seconds (0 means none in source). Redis-side persistence depends on how Redis is run, which the docs do not cover.
- Session key defaults to `={{ $json.sessionId }}`, or a custom key, or the Chat Trigger's session (`memory/descriptions.ts`).
- The compose file defines no Postgres or Redis. n8n uses its default store in `n8n_data`. Persistent chat memory means adding a service, or one more database for n8n. Hermes keeps its own memory, so interface-level history may sit in two places.

## 5. Concurrency

- **Regular mode:** no limit by default. `N8N_CONCURRENCY_PRODUCTION_LIMIT` caps production executions, with a FIFO queue. Only webhook and trigger-started runs count. Manual, sub-workflow and error runs do not (Docs: concurrency control).
- **Queue mode:** needs Redis and Postgres. SQLite is not supported for it. Workers default to 10 concurrent jobs (Docs: queue mode). Not useful for one user on one GPU.
- **Subagents in parallel:** the docs say nothing. In source, an agent's tool calls become engine requests that are queued as nodes on the execution stack and run by the same loop (`requests-response.ts`, `workflow-execute.ts`, source @3.4.2). My reading is that subagents inside one execution run one after another. Not confirmed by a test.
- Separate webhook executions can overlap in regular mode. Ollama still serves one request at a time here, so parallelism on the GPU is zero either way.
- Community: parallel execution of agents needs sub-workflows (forum thread, unresolved).

## 6. Hermes Agent subagents (v0.23.6)

Source: `website/docs/user-guide/features/delegation.md` at tag `v0.23.6`, plus the live docs page.

- `delegate_task` exists. One call takes `goal` and `context`, or a `tasks` array of up to `delegation.max_concurrent_children` (default 10). Parent-side limits: `max_spawn_depth` 1 by default, `max_iterations` 250.
- Subagents start with a fresh conversation. The `context` and `goal` arrive as the first user message. The system prompt "carries nothing task-specific".
- Custom system prompt per call: not supported. `delegate_task` has no `role` parameter and a passed value is ignored. SOUL.md is excluded from subagent prompts.
- What works instead:
  - Paste the vault file body into `context`. The parent has to read the file and include it. It is the first user message, kept verbatim through compression. This follows from the docs, not a documented vault pattern.
  - `profile_routes` (advanced-delegation plugin) runs a child under a named profile with that profile's `SOUL.md`, model and credentials. Profiles live under `HERMES_HOME`, not the vault (see hermes-agent-personas.md).
- Children inherit the parent's toolsets and cannot widen them. Leaf children cannot call `delegate_task`, `clarify`, `memory`, `send_message` or `cronjob_manage`.
- Model override: `delegation.model` and `delegation.provider` for all children, or `model_map` routes (plugin).
- The Hermes release page for v0.23.6 does not mention delegation changes.

## 7. Telemetry and cloud

- **AI Agent, LangChain and MCP nodes:** no cloud dependency found. `LmChatOllama` sends requests to the credential's base URL only, through `proxyFetch` with an egress filter. Tracing callback `N8nLlmTracing` writes into the execution log. I could not fetch its source, so its destinations are UNVERIFIED. A grep of `nodes-langchain` for `ai.enabled` found no use (source @3.4.2).
- **`N8N_AI_ENABLED`:** defined in `ai.config.ts` with default `false`, described as gating "AI features (such as AI nodes and AI assistant)". In the CLI source I checked, it only feeds the config and settings objects. No langchain node reads it. Nodes should work with it `false`. Not tested.
- **Documented phone-home paths:** diagnostics, version notifications and templates. Docs "Isolate n8n" lists `N8N_DIAGNOSTICS_ENABLED`, `N8N_VERSION_NOTIFICATIONS_ENABLED` and `N8N_TEMPLATES_ENABLED`, and says to clear `EXTERNAL_FRONTEND_HOOKS_URLS` and the two `N8N_DIAGNOSTICS_CONFIG_*` variables. Compose sets the first three false. It does not set the `EXTERNAL_FRONTEND_HOOKS_URLS` or `N8N_DIAGNOSTICS_CONFIG_*` variables to empty. Check the image defaults.
- `N8N_DIAGNOSTICS_ENABLED=false` also disables Ask AI in the Code node (Docs: deployment env vars).
- Compose also uses `WEBHOOK_URL`. The docs call it a deprecated alias of `N8N_WEBHOOK_URL` since 2.35.0, and it still works with a warning.
- With `n8n_net` internal, egress is blocked at the network level regardless. License renewal and `N8N_AI_GATEWAY_ENABLED` are covered by compose flags. I did not audit them against source.

## Assessment: biggest blocker

The voice path is the blocker, and the cause is the model and GPU more than n8n.

1. **Sequential LLM calls on one GPU.** An orchestrator-then-subagent design needs at least two model calls, each serialised by `OLLAMA_NUM_PARALLEL=1`, each carrying tool schemas in an 8k context. Sub-second to first audio is unlikely with a local 8B model through two hops. n8n adds a hop but is not the main cost. UNVERIFIED without measurement.
2. **No fit for Pipecat's LLM interface.** Pipecat expects OpenAI-style SSE. n8n streams its own `begin`/`item`/`end` JSON, and has no native `/v1/chat/completions`. A community template or a custom Pipecat service would be needed. Tool calls made inside n8n would not be visible to Pipecat as OpenAI tool calls, which is probably what the voice agent wants.
3. **Streaming is limited to the agent node.** The nested path (orchestrator, then AI Agent Tool, then answer) is not shown to stream the subagent's tokens to the caller. UNVERIFIED. Only the final output of the root agent is the safe assumption.
4. **Reliability of `hermes3:8b` tool calling in n8n.** Community reports show 7B to 8B models dropping tool calls once more than one or two tools are attached. The orchestrator pattern depends on exactly that.
5. **Dynamic subagents do not map to the node model.** Name, toolset and tool list are fixed on the canvas. Runtime selection needs a workflow-tool indirection and one fixed agent per toolset.

Hermes already offers an OpenAI-compatible streaming API and an MCP client. A lighter shape is: voice and Telegram talk to Hermes directly, and n8n provides scheduled and webhook automations that Hermes calls through MCP. That keeps the sub-second path out of n8n. It is a suggestion, not tested.

## Sources

Accessed 2026-12-02 unless stated. Docs pages are "latest", not version-pinned.

n8n
- Release n8n@3.4.2, released 2026-12-02: https://github.com/n8n-io/n8n/releases
- Source at tag `n8n@3.4.2` (commit cb7e8945cf300ff4a6098f487ccb572e429895ae): https://github.com/n8n-io/n8n/tree/n8n@3.4.2
  - `packages/@n8n/nodes-langchain/nodes/llms/LMChatOllama/`, `LMOllama/description.ts`
  - `.../nodes/agents/Agent/agents/ToolsAgent/options.ts`, `V3/helpers/runAgent.ts`, `Agent/V3/AgentToolV3.node.ts`
  - `.../nodes/memory/MemoryBufferWindow/`, `MemoryPostgresChat/`, `MemoryRedisChat/`, `descriptions.ts`
  - `packages/core/src/execution-engine/node-execution-context/utils/create-node-as-tool.ts`, `file-system-helper-functions.ts`
  - `packages/core/src/execution-engine/requests-response.ts`, `workflow-execute.ts`
  - `packages/@n8n/config/src/configs/ai.config.ts`, `security.config.ts`
- AI Agent node: https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.agent/
- Tools Agent: https://docs.n8n.io/integrations/builtin/cluster-nodes/root-nodes/n8n-nodes-langchain.agent/tools-agent/
- AI Agent Tool: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.toolaiagent/
- Call n8n Workflow Tool: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.toolworkflow/
- Use AI for parameters (`$fromAI`): https://docs.n8n.io/build/integrate-ai/ai-examples/use-ai-for-parameters
- Ollama Chat Model: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.lmchatollama/ and `/common-issues/`
- Webhook node: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/
- Stream real-time responses: https://docs.n8n.io/build/understand-workflows/understand-executions/stream-real-time-responses
- MCP Server Trigger: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-langchain.mcptrigger/
- MCP Client Tool: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.toolmcp/
- Simple Memory: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.memorybufferwindow/
- Postgres Chat Memory: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.memorypostgreschat/
- Redis Chat Memory: https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.memoryredischat/
- Concurrency control: https://docs.n8n.io/hosting/scaling/concurrency-control/
- Queue mode: https://docs.n8n.io/hosting/scaling/queue-mode/
- Read/Write Files from Disk: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.readwritefile/
- Extract From File: https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.extractfromfile/
- Security env vars: https://docs.n8n.io/hosting/configuration/environment-variables/security/
- Deployment env vars: https://docs.n8n.io/hosting/configuration/environment-variables/deployment/
- Endpoints env vars: https://docs.n8n.io/hosting/configuration/environment-variables/endpoints/
- Isolate n8n: https://docs.n8n.io/hosting/configuration/configuration-examples/isolation/

Community (reports, not primary)
- Tool chain with local Ollama models, n8n 2.10.3: https://community.n8n.io/t/tool-calling-chain-with-local-ollama-models-7b-14b-2nd-tool-never-executed/280320
- Ollama, thinking and MCP: https://community.n8n.io/t/n8n-ollama-thinking-mcp-servers-very-bad-experience/293611
- Respond to Webhook streaming, 1.123.0: https://community.n8n.io/t/streamin-respond-to-webhook-node-does-not-have-same-behaviour-as-streaming-ai-agent-node/232076
- OpenAI-compatible webhook request: https://community.n8n.io/t/openai-compatible-webhook-node/227392
- Template 9438: https://n8n.io/workflows/9438-create-universal-openai-compatible-api-endpoints-for-multiple-ai-workflows/
- Template 16553: https://n8n.io/workflows/16553-proxy-openai-style-chat-completions-to-gemini-with-async-webhooks/
- `$fromAI` in workflow tools under MCP trigger (closed stale, n8n 1.91.3): https://github.com/n8n-io/n8n/issues/15320

Hermes Agent
- Release v0.23.6, 2026-12-02: https://github.com/NousResearch/hermes-agent/releases
- Delegation (also read at tag v0.23.6, `website/docs/user-guide/features/delegation.md`): https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation
- API server: https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server
- MCP: https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp
- Related local note: docs/research/hermes-agent-personas.md

Local
- /mnt/c/Users/Sardonnay/Desktop/Personal/personal_ai/docker-compose.yml (n8n service, lines 231 to 297)
