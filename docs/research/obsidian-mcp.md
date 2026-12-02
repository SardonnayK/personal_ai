# Obsidian MCP landscape for the self-hosted personal AI stack

Accessed 2026-12-02 (UTC). Host: Windows + Docker Desktop (WSL2), Obsidian desktop on Windows, vault bind-mounted into containers. Consumers: Pipecat 1.17, n8n 3.4.2, later Nous Hermes Agent and DeepSeek Harness (DSH), all talking to `hermes3:8b` on Ollama.

Labels: **[V]** verified from a source read this session (URL given). **[I]** inferred (reasoning, or a source that is secondary or incomplete). GitHub data came from the GitHub API and raw README/source files; star counts are context only, not a quality signal.

## Summary: comparison table

| Server (repo) | Latest release | Needs Obsidian running | Transport | Official Docker image | Access control | Transport auth | Licence | Maintenance (2026-12-02) |
|---|---|---|---|---|---|---|---|---|
| **Obsidian official** | none: no official MCP server. Official CLI exists (1.12+) | CLI: yes | CLI only, not MCP | no | n/a | n/a | proprietary app | n/a |
| **Local REST API plugin, built-in MCP** (coddingtonbear/obsidian-local-rest-api) | 5.6.0, 2026-11-27 | yes (runs inside Obsidian) | Streamable HTTP at `/mcp/`, HTTPS 27124 (self-signed) or HTTP 27123 | n/a (it is an Obsidian plugin) | none per path or tool; `.obsidian` blocked; conditional writes | Bearer API key | MIT | very active; 4 high-severity advisories since 2026-06, all fixed |
| **cyanheads/obsidian-mcp-server** | v3.9.0, 2026-11-11 | yes (wraps the REST plugin) | stdio or Streamable HTTP (port 3010, path `/mcp`) | yes, `ghcr.io/cyanheads/obsidian-mcp-server:3.9.0` | **read allowlist, write allowlist, deny list, read-only switch**, commands off by default | `none`, `jwt`, `oauth` | Apache-2.0 | active; path policy shipped 2026-10-30 (young) |
| **bitbonsai/mcpvault** | v0.18.9, 2026-12-01 | no | stdio only | no | `--read-only`; `--exclude` (search/list only); built-in deny of dotfiles, `.obsidian`, `.git` | none (stdio) | MIT | very active; 7 path-bypass advisories, 5 since 2026-10-23 |
| **StevenStavrakis/obsidian-mcp** | v2.0.0 (npm 2.0.1), 2026-08-14 | no | stdio only | no | explicit vault allowlist; revision preconditions; trash and journal | none (stdio) | MIT | no commits since 2026-08-14 |
| **MarkusPfundstein/mcp-obsidian** | PyPI 0.2.3, 2026-08-20; last commit 2026-08-31 | yes (REST plugin) | stdio only | Dockerfile in repo, no published image | none | REST key to plugin | MIT | slow; 101 open issues and PRs |
| **aaronsb/obsidian-mcp-plugin** | 0.12.11 stable 2026-10-30 (0.13.0 pre-release same day) | yes (in-plugin) | HTTP 3001, HTTPS 3443 (loopback by default) | n/a (plugin) | "read-only mode" and path permissions in plugin settings (README only) | API key | MIT | active |
| **istefox/obsidian-mcp-connector** | 3.3.0, 2026-10-29 | plugin mode: yes. `obsidian-mcp-headless`: no | HTTP on loopback; headless stdio or HTTP on 127.0.0.1 | n/a (plugin); headless is a Node script | per-token tool allowlist and profiles; no path ACL | Bearer token per client | MIT | active; 145 stars |
| **smith-and-web/obsidian-mcp-server** | v1.18.1, 2026-11-20 | no | **SSE only** (`/sse`), listens on all interfaces | yes, `ghcr.io/smith-and-web/obsidian-mcp-server` | none | optional bearer key | MIT | active; 20 stars |
| jacksteamdev/obsidian-mcp-tools | 0.2.33, 2026-05-13 | yes | HTTP | n/a | n/a | n/a | MIT | **archived** |

## Top two for this setup

1. **cyanheads/obsidian-mcp-server (v3.9.0) in front of the Local REST API plugin.** It is the only candidate with the three-zone policy built in: `OBSIDIAN_READ_PATHS`, `OBSIDIAN_WRITE_PATHS`, `OBSIDIAN_DENY_PATHS` and `OBSIDIAN_READ_ONLY` [V]. It has an official image, serves Streamable HTTP so other containers can reach it, and reaches the Windows app at `host.docker.internal:27123` as its README documents [V]. Run one instance per policy (Personal read-only, Machine read-write, one per Project). The cost: it depends on Obsidian running, the policy feature is five weeks old, and the plugin's API key stays all-powerful (see Facts).
2. **bitbonsai/mcpvault (v0.18.9) with the vault root set to a zone folder.** It needs no Obsidian and no plugin, has `--read-only`, and never sees folders outside the root you mount, so the container boundary does the enforcing [I for the mount approach, V for the flags]. The cost: stdio only (needs a bridge for n8n, which has no stdio), no per-path rules inside one vault, and a steady stream of path-bypass advisories, so pin the version and mount only the zone you intend to expose.

The Local REST API plugin's own MCP endpoint is the simplest wiring but has no access control at all, so it cannot serve three zones directly.

## 1. Candidates in detail

### 1.0 Official Obsidian

- **No official MCP server** [V]. The Obsidian changelog page (https://obsidian.md/changelog/) lists 1.15.1 (2026-11-12) with CLI items and no MCP entry. The Local REST API README says third-party servers exist and recommends its built-in one (https://github.com/coddingtonbear/obsidian-local-rest-api).
- **Official CLI** [V https://obsidian.md/help/cli]: needs installer 1.12.7+, enabled in Settings, and "requires the Obsidian app to be running" (the first command launches it). Commands cover files (`read`, `create`, `move`, `rename`, `delete`), daily notes, `search`, properties, tags, links (`backlinks`, `links`, `unresolved`), templates, tasks, and developer commands including `eval`. Windows ships `Obsidian.com` beside `Obsidian.exe`. The page does not name a transport and does not mention MCP. It is a local process on the Windows host, so a Linux container cannot call it **[I]**.
- **obsidian-headless** [V https://github.com/obsidianmd/obsidian-headless]: a CLI client for Obsidian Sync and Publish only, needs an Obsidian account, no MCP. Irrelevant here.

### 1.1 Local REST API plugin with built-in MCP (the base layer)

- Repo https://github.com/coddingtonbear/obsidian-local-rest-api, MIT, release **5.6.0 (2026-11-27)**, minimum Obsidian 1.15.1 [V manifest.json]. The MCP server arrived in 4.0.0 on 2026-05-15 [V release notes]. Desktop only [V manifest `isDesktopOnly`].
- **Transport** [V README]: Streamable HTTP at `/mcp/`; revisions `2026-07-28` (stateless) plus sessionful `2024-10-07` to `2025-11-25`. HTTPS on 27124 with a locally generated CA; optional plain HTTP on 27123 ("Enable HTTP server", off by default, `enableInsecureServer: false` [V constants.ts]). Ports are per vault; two open vaults on the same defaults clash.
- **Tools (20)** [V README]: `vault_list`, `vault_read`, `vault_read_binary`, `vault_get_download_url`, `vault_get_upload_url`, `events_get_listener_url`, `vault_write`, `vault_append`, `vault_patch` (heading, block or frontmatter field), `vault_delete` (trash by default), `vault_move`, `vault_copy`, `vault_get_document_map`, `active_file_get_path`, `search_query` (JsonLogic), `search_simple`, `tag_list`, `command_list`, `command_execute`, `open_file`. Note JSON carries `links` and `backlinks` (4.0.0 notes). No daily-note or template tool in the MCP list; `command_execute` can run any command-palette command.
- **Access control:** none beyond the API key. A grep of the README finds no read-only mode, folder allow/deny list or tool switch [V by absence]. It always refuses the config directory (`.obsidian`) unless an advanced setting is turned on. Conditional writes (`If-Match` / `ifMatch`) prevent lost updates between clients since 5.5.0.
- **Auth:** `Authorization: Bearer <api key>`; wrong keys throttled to 10 per minute per source from 5.4.0 [V].
- **Security history** [V `gh api .../security-advisories`]: GHSA-62gx-5q78-wrvx (2026-06-04, `%2F` path traversal, host file read/write/delete), GHSA-j9qv-qgpv-345g (2026-09-21, MCP `vault_write` traversal), GHSA-66m9-r757-qvq7 (2026-10-06, authenticated RCE via writing `.obsidian`), GHSA-h363-vqpq-479g (2026-11-27, `../vault/` containment bypass; fixed in 5.6.0). All rated high. Run 5.6.0 or later.
- **Binding:** default `127.0.0.1`, configurable "Binding host" and extra certificate "Subject alternative names" [V src/constants.ts `DefaultBindingHost`, README, src/i18n.ts].

### 1.2 cyanheads/obsidian-mcp-server

- Repo https://github.com/cyanheads/obsidian-mcp-server, Apache-2.0, **v3.9.0 (2026-11-11)**; npm `obsidian-mcp-server` latest 3.9.0 [V npm registry]. Weekly releases since September. No published security advisories [V `gh api`], but changelog entries 3.6.1 to 3.9.0 are tagged "Security" [V CHANGELOG.md].
- **Needs Obsidian:** yes, it is a typed client for the Local REST API plugin (v4.0.0+; periodic notes need the separate `local-rest-api-periodic-notes` extension from plugin 5.0.2) [V README]. When nothing answers, calls fail with `obsidian_unreachable` [V README]; the MCP server itself stays up **[I]**.
- **Transport** [V README, `.env.example`]: `MCP_TRANSPORT_TYPE=stdio|http`; HTTP on `MCP_HTTP_PORT=3010`, path `/mcp`, default host `127.0.0.1` (the Docker image defaults to `0.0.0.0`, stateful sessions). Image: `ghcr.io/cyanheads/obsidian-mcp-server`, tags include `3.9.0` (index digest `sha256:a3db8c53...`) and `latest` [V GHCR registry API]. Upstream URL: `OBSIDIAN_BASE_URL=http://host.docker.internal:27123` per the README's Docker section; `OBSIDIAN_VERIFY_SSL` defaults to `false` so the self-signed HTTPS port works.
- **Tools (14; 12 by default)** [V README]: `obsidian_get_note` (content, full, document-map, section; `includeLinks`), `obsidian_list_notes`, `obsidian_list_tags`, `obsidian_search_notes` (text, JsonLogic, optional Omnisearch), `obsidian_write_note`, `obsidian_append_to_note`, `obsidian_patch_note`, `obsidian_replace_in_note`, `obsidian_manage_frontmatter`, `obsidian_manage_tags`, `obsidian_delete_note`, `obsidian_open_in_ui`, plus opt-in `obsidian_list_commands` and `obsidian_execute_command` (`OBSIDIAN_ENABLE_COMMANDS=true`). Daily/periodic notes via `target: periodic`. No move/rename tool, no dedicated backlinks tool (JsonLogic regex recipe in README), no templates.
- **Access control** [V README "Path policy"]:
  - `OBSIDIAN_READ_PATHS`, `OBSIDIAN_WRITE_PATHS` (write implies read), `OBSIDIAN_DENY_PATHS` (wins over both, hides from listings, search hits and tag counts), `OBSIDIAN_READ_ONLY=true` (removes every write tool and the command pair from `tools/list`).
  - Matching is prefix, recursive, case-insensitive, NFC-normalised; vault root as an entry fails startup.
  - Under a scope, search is evaluated in the server over readable notes only and Omnisearch is withheld; scoped notes carry no `links`/`backlinks` fields.
  - Server `instructions` state the active scope to the model.
  - `OBSIDIAN_DELETE_ELICITATION=true` adds a confirm step (needs a client that supports elicitation and a stateful session).
  - No env var selects an arbitrary subset of tools. In `jwt`/`oauth` mode the framework supports per-tool scopes (`tool:NAME:read` via the `mcp_tool_scopes` claim) [V `.env.example`]; whether this server's tools declare scopes is **[I: not read]**.
- **Auth** [V]: `MCP_AUTH_MODE=none|jwt|oauth`, `MCP_AUTH_SECRET_KEY`, optional audience/issuer. Default `none`: "every caller acts on your vault with your `OBSIDIAN_API_KEY`".
- **Limits** [V README]: plugin v4.x misplaces heading writes in CRLF (Windows) notes; v5+ handles them. Policy is per instance (env), not per caller **[I]**.

### 1.3 bitbonsai/mcpvault

- Repo https://github.com/bitbonsai/mcpvault, MIT, **v0.18.9 (2026-12-01)**; npm `@bitbonsai/mcpvault` 0.18.9 [V]. Requires Node 22.12+.
- **Obsidian not needed**, no plugin [V README "How it connects"]. **stdio only**, "no network exposure" [V README]. No Dockerfile in the repo (only the website's compose file) [V repo tree].
- **Tools (18)** [V README]: `read_note`, `write_note` (overwrite/append/prepend), `patch_note`, `delete_note`, `move_note`, `move_file`, `get_note_outline`, `read_note_lines`, `list_directory`, `read_multiple_notes`, `search_notes` (BM25), `get_frontmatter`, `update_frontmatter`, `get_notes_info`, `get_vault_stats`, `manage_tags`, `list_all_tags`, `wiki_link`. No heading-targeted append, no daily notes, no templates, no backlinks tool.
- **Access control** [V README]: `--read-only` hides mutating tools and rejects them if called; `--exclude <subtree>` hides folders from `search_notes` and `list_directory` only ("direct read and write tools remain available for excluded paths"); built-in blocks on `.obsidian`, `.git`, `node_modules`, dotfiles; extension allowlist (`.md`, `.markdown`, `.txt`, `.base`, `.canvas`); `delete_note` and `move_file` need a confirmation path.
- **Writes** [V source `src/filesystem.ts`]: temp file plus `rename` (atomic), per-path locks that are "instance-local locks only".
- **Security history** [V `gh api`]: 7 published advisories: PathFilter bypasses (2026-06-17, 06-18), unresolved-symlink write escape (10-23), Windows drive-qualified write paths (11-29), then four on 2026-12-01 (move_file extension bypass and Windows short names, vault-internal symlinks, extensionless files). Whether 0.18.9 contains all fixes was **[I: not checked]**; it was published after them. Windows host paths are exactly the weak spot, which matters here.

### 1.4 StevenStavrakis/obsidian-mcp

- Repo https://github.com/StevenStavrakis/obsidian-mcp, MIT, **v2.0.0 (2026-08-14)**, npm `obsidian-mcp` latest 2.0.1 (2026-08-14); **no commit since 2026-08-14** [V]. 754 stars.
- No Obsidian needed; stdio only; "never listens on a network interface or sends telemetry" [V README]. No Docker image.
- **Tools (12)** [V]: `obsidian_list_vaults`, `read_note`, `create_note`, `edit_note` (append/prepend/replace exact text), `delete_note`, `move_note` (rewrites backlinks), `create_directory`, `search_vault`, `add_tags`, `remove_tags`, `rename_tag`, `manage_tags`.
- **Safety** [V]: etag preconditions (`if_match`), transaction journal and 30-day recovery, trash by default, reserved `.obsidian*`, `.git`, `.trash`, symlinks refused, up to 10 explicit vaults. No read-only flag, no tool filter. Each vault must contain `.obsidian`.
- No published advisories [V]. Dormant for 3.5 months, so low confidence on future fixes.

### 1.5 MarkusPfundstein/mcp-obsidian

- Repo https://github.com/MarkusPfundstein/mcp-obsidian, MIT, 4,559 stars. No GitHub releases; PyPI `mcp-obsidian` 0.2.3 (2026-08-20); last commit 2026-08-31 ("dockerize") [V].
- Needs Obsidian + REST plugin; stdio only; Docker via your own `docker compose build` and `run --rm -T` (no published image); `OBSIDIAN_HOST` defaults to `host.docker.internal` in the compose setup [V README].
- **Tools:** README lists 7; `server.py` registers 15 [V]: list files (vault, dir), get file contents, search, patch, append, put, delete, JsonLogic search, search by tag, get frontmatter, batch get, periodic notes, recent periodic notes, recent changes. No move, no backlinks.
- Requires `mcp` >=1.1,<2.0 (breaks on `mcp` 2.x) [V README]; `verify_ssl` is hard-coded `False` [V obsidian.py]. No access control, no advisories. Superseded in practice by the plugin's built-in MCP and cyanheads.

### 1.6 Others found

- **aaronsb/obsidian-mcp-plugin** ("Semantic Notes Vault MCP") https://github.com/aaronsb/obsidian-mcp-plugin: in-plugin, 8 composite tools (`vault`, `edit`, `view`, `graph`, `workflow`, `dataview`, `bases`, `system`), HTTP 3001 / HTTPS 3443, API key; README claims read-only mode and path permissions, details not verified. Stable 0.12.11, 0.13.0 pre-release (2026-10-30). MIT. Composite tools cut tool count but each carries many actions, which may not help an 8B model **[I]**.
- **istefox/obsidian-mcp-connector** https://github.com/istefox/obsidian-mcp-connector: 66 tools, per-token profile (All/Core/Adaptive) and "Limit to specific tools" hard allowlist, `readOnlyHint`/`destructiveHint` annotations, `expectedContent` preconditions. Broker on 127.0.0.1:27200; README says it works from a container via `host.docker.internal` on Docker Desktop. Its headless build (`obsidian-mcp-headless`, Node 24.11+, 54 tools) binds `127.0.0.1` only in HTTP mode, so another container cannot reach it without a sidecar or proxy. No path ACL. MIT, 3.3.0 (2026-10-29) [V README].
- **smith-and-web/obsidian-mcp-server** https://github.com/smith-and-web/obsidian-mcp-server: filesystem server, ~31 tools plus optional pgvector semantic search (can use Ollama embeddings), SSE only, listens on all interfaces, optional `API_KEY`, optional `REQUIRE_TAILSCALE_LOGIN`; no read-only or path controls [V README]. SSE is the legacy transport; Pipecat and n8n still support it (section 3).
- **jacksteamdev/obsidian-mcp-tools**: archived 2026-05-13 [V]. Skip.
- Not examined: Graphthulhu, newtype-01/obsidian-mcp (stale since Aug 2025 per a third-party review, https://chatforest.com/reviews/obsidian-mcp-servers/ [I]).

## 2. Running headless in Docker on WSL2

### 2.1 Reaching the Obsidian plugin from a container

- **The host name** [V https://docs.docker.com/desktop/features/networking/networking-how-tos/]: `host.docker.internal` "resolves to the internal IP address of your host". The page says nothing about loopback or WSL2.
- **Loopback-bound services** [V cyanheads README; V istefox README]: the plugin binds `127.0.0.1` by default. cyanheads documents `OBSIDIAN_BASE_URL=http://host.docker.internal:27123` for Docker Desktop, and istefox says Docker Desktop and Podman Desktop "deliver those names to the host's loopback, where the vault listens", while Docker Engine on Linux does not. So a default-bound plugin should be reachable from containers on Docker Desktop. Both are project READMEs, not Docker documentation; test it once from a container (`curl http://host.docker.internal:27123/`) before building on it. **[I]** that the same holds with your Windows firewall profile.
- **If it is not reachable:** set the plugin's "Binding host" to `0.0.0.0` [V setting exists]. That exposes the API key endpoint to the LAN, so restrict it with Windows Firewall **[I]**.
- **TLS** [V README, i18n]: HTTPS 27124 uses a plugin CA that is name-constrained to `127.0.0.1`, `localhost`, the binding host and the "Subject alternative names" you list. To use `host.docker.internal` over HTTPS, add it there and click "Re-generate certificates", then give each client that CA. Simpler: enable the plain HTTP port 27123 and keep it off the LAN. cyanheads accepts the self-signed cert by default (`OBSIDIAN_VERIFY_SSL=false`).
- **Consumers talking to the plugin's own `/mcp/`** cannot skip verification: Pipecat's `MCPClient` builds its httpx client with headers and timeouts only [V pipecat v1.17.0 `mcp_service.py`], and n8n's node has no TLS toggle in its parameter list [V McpClientTool.node.ts]. Use the HTTP port or trust the CA in the container **[I]**.
- **Plugin versions:** 5.6.0 needs Obsidian 1.15.1 or later [V manifest]. Obsidian 1.15.1 was released 2026-11-12 [V changelog].

### 2.2 When Obsidian is not running

- REST-plugin servers (the plugin itself, cyanheads, mcp-obsidian, istefox plugin mode, aaronsb) are unavailable: the plugin runs inside the app **[I from architecture; README states the server "runs inside Obsidian"]**. Behaviour by layer:
  - Plugin `/mcp/` endpoint: connection refused. Pipecat's `MCPClient` opens the session on first `tools()`; whether a failure there aborts pipeline startup is **[I: not tested]**, so wrap it and degrade to no tools.
  - cyanheads: server up, tool calls return `obsidian_unreachable` [V error name].
- Windows does not start Obsidian by itself; the user must launch it (or add it to startup) **[I]**. Vault indexing after launch can leave links and backlinks incomplete; the plugin exposes `listeningSince`, `lastResolvedAt` and `lastActivityAt` on `GET /` for this [V README "Server state"].
- Filesystem servers (mcpvault, StevenStavrakis, smith-and-web, istefox headless) do not care [V READMEs].

### 2.3 Filesystem servers and concurrency with Obsidian open

- **Lost updates:** a filesystem server and Obsidian can edit the same note. Mitigations in the candidates: mcpvault writes via temp file plus `rename` but has "instance-local locks only" and no cross-process coordination [V `filesystem.ts`]; StevenStavrakis uses etag preconditions and transactions [V README]; the REST plugin has `If-Match` since 5.5.0 [V]. cyanheads writes go through the plugin, so Obsidian itself applies them (no external file race) **[I]**.
- **Obsidian reload of external edits:** Obsidian shows "has been modified externally, merging changes automatically" for changed open files (forum reports) and a May 2026 bug report shows an open note not refreshing after an external edit on macOS (https://forum.obsidian.md/t/obsidian-doesnt-reload-the-current-file-when-it-is-changed-outside-of-obsidian/114185) [V forum, not official docs]. Official Obsidian documentation on this was not found.
- **Windows folder bind-mounted into Linux containers** [V https://docs.docker.com/desktop/features/wsl/best-practices/]: Linux containers receive file-change events only when the files live in the Linux filesystem, and bind-mounting `/mnt/c` is slower. Consequences **[I]**: any in-container watcher or indexer (istefox headless watcher, smith-and-web indexer scans on a 60 s interval) may miss Windows-side edits; plain read/write servers are unaffected apart from speed. Container writes to the `C:\` share appear in Obsidian through Windows file notifications **[I: not tested]**.
- **Temp files:** mcpvault creates `.mcpvault-<uuid>.tmp` beside the target [V source]; dotfiles are not indexed by Obsidian **[I]**. File ownership and permissions on the Windows share are Docker Desktop's mapping **[I]**.

## 3. MCP client support in each consumer

| Consumer | Client support | Transports | Tool filtering | Notes |
|---|---|---|---|---|
| **Pipecat 1.17.0** | `pipecat.services.mcp_service.MCPClient` [V source at tag v1.17.0] | stdio, SSE, Streamable HTTP | `tools_filter` list; `tools_arguments` injects fixed args and hides them from the schema | converts MCP tools into `FunctionSchema` / `ToolsSchema` |
| **n8n 3.4.2** | MCP Client Tool node (typeVersion up to 1.4) and a separate MCP Client node [V source at tag n8n@3.4.2] | SSE, Streamable HTTP (default from node v1.2); no stdio | Include all / selected / all except | header, bearer, multi-header and OAuth2 auth |
| **Nous Hermes Agent** | `mcp_servers` in `~/.hermes/config.yaml` [V docs] | stdio, HTTP (Streamable), legacy SSE | `tools.include` / `tools.exclude` with globs | no documented option to skip TLS verification |
| **DeepSeek Harness** | `@deepseek-ai/dsh-mcp-client`, one entry per server [V docs/subsystems/mcp.md] | stdio, Streamable HTTP (no SSE listed) | `tools.restrict()` allow/deny masks; `toolLoading: on-demand` | developer preview |

### 3.1 Pipecat 1.17

- `MCPClient(server_params, tools_filter=None, tools_output_filters=None, tools_arguments=None)`; accepts `StdioServerParameters`, `SseServerParameters`, `StreamableHttpParameters` [V source]. `await mcp.tools()` returns a `ToolsSchema` whose handlers register automatically when passed to `LLMContext(tools=...)`; `register_tools` is deprecated since 1.8.0 [V].
- **Schema conversion** [V source]: each MCP tool becomes `FunctionSchema(name, description, properties, required, handler)`, i.e. top-level `inputSchema.properties` and `required` only. Fixed arguments from `tools_arguments` are removed from the schema and merged into every call, overriding model-supplied values. This is a real policy lever for small models (hide `vault` or `ifMatch` parameters), though not a security boundary against the server.
- `OLLamaLLMService` is an `OpenAILLMService` subclass and function calling is shown in `examples/function-calling/function-calling-ollama.py` [V earlier research and source]. The shipped MCP examples use Gemini, not Ollama (`examples/mcp/mcp-streamable-http.py`) [V], so the MCP-plus-Ollama combination is **[I]** from the shared `LLMContext(tools=...)` path.
- Needs the `mcp` extra: `mcp[cli]>=2.1.1,<3` [V pyproject]. Add `mcp` to the install line in the earlier research. Sessions are held open for the pipeline's life and reconnect after a lost connection [V docstring].
- HTTP client is created with headers and timeouts only, no TLS parameter [V], so bearer headers work and custom CA trust must come from the container environment **[I]**.

### 3.2 n8n 3.4.2

- Source at tag `n8n@3.4.2`: MCP Client Tool node `version: [1, 1.1, 1.2, 1.3, 1.4]`, default 1.4; v1 is SSE only, v1.1 has a transport select defaulting to SSE, v1.2+ defaults to `httpStreamable`; `includeTools` / `excludeTools` parameters [V]. Auth options: none, header, bearer, multiple headers, MCP OAuth2 [V `shared/types.ts`].
- The docs page still describes an "SSE Endpoint" only (https://docs.n8n.io/integrations/builtin/cluster-nodes/sub-nodes/n8n-nodes-langchain.toolmcp/) [V], so it lags the code.
- A separate **MCP Client** node (v1.1) calls one tool directly from a workflow, without an agent [V source listing]. Useful for deterministic note writes with no LLM in the loop.
- No stdio node, so mcpvault-style servers need an HTTP bridge (section 5.3).

### 3.3 Nous Hermes Agent

- [V https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp]: `mcp_servers.<name>` with `command`/`args`/`env` (stdio) or `url` + `headers` (HTTP), `transport: sse` for legacy; OAuth 2.1 and mTLS client certs; `tools.include`/`tools.exclude` with glob patterns (`include` wins); `lazy`, `timeout`, `connect_timeout`; tools register as `mcp_<server>_<tool>`. The page documents no way to disable server certificate verification.
- Earlier research found the agent needs 64k context, which does not fit with this model on 8 GB [V component-verification.md], so this consumer is conditional.

### 3.4 DeepSeek Harness

- [V https://github.com/deepseek-ai/deepseek-harness `docs/subsystems/mcp.md`, `packages/mcp/mcp-client/README.md`, `docs/config-catalog.md`]: no server enabled by default; config per server `transport: stdio` (`command`, `args`, `env`, `cwd`) or `streamable-http` (`url`, `headers`); tool names `mcp__<serverName>__<rawName>`; auto-reconnect; MCP prompts, elicitation and resource subscriptions unsupported. Tool restriction through `tools.restrict()` allow/deny masks, but "on-demand loading is outside tool restrictions" per the README limits section.
- Third-party guides were not used. Developer preview with breaking changes [V earlier research].

## 4. Small-model tool use

- **Hermes 3 8B on Ollama, concrete report** [V https://github.com/NVIDIA/NemoClaw/issues/2731]: opened 2026-04-30, closed 2026-05-08. `hermes3:8b` on Ollama returned tool calls as JSON text in `content` (empty `tool_calls`, `finish_reason: stop`) under an agent-shaped request with about six tools, a metadata preamble and a long system prompt, while a single-tool probe worked. The reporter blamed Ollama's template parsing; a vLLM `--tool-call-parser hermes` run also leaked tool text under multi-tool prompts. The closing fix was at the agent layer (PR #2737) and the thread does not detail it. One issue, one reporter, ARM64 host: credible but not a benchmark.
- **Tool-count degradation, 8B class** [V https://arxiv.org/html/2411.15399v1]: "Less is More" (DATE paper) tested Hermes2-Pro-8b, Llama3.1-8b, Mistral-8b, Phi3-8b and Qwen2 variants on BFCL (51 functions) and GeoEngine (46 tools per query). Its example: Llama3.1-8b-q4_K_M failed with 46 tools and succeeded with 19; the paper attributes it to "the large number of available options confusing the LLM". It tested Hermes2-Pro-8b, not Hermes 3, and gives no full-tool-set baseline for Hermes. A "degrades after 20 to 25 functions" figure appears on a ResearchGate snippet and was **not found in the paper**; do not cite it.
- **Tool selection at scale** [V abstract only, https://arxiv.org/abs/2505.03275]: RAG-MCP reports tool selection accuracy of 43.13% with retrieval against 13.62% baseline on an MCP stress test and over 50% fewer prompt tokens. The abstract does not name the model; an "85% at 5 tools to 45% at 20" figure on an alphaXiv summary was not confirmed in the paper, so it is not used.
- **Newer work** [V abstract https://arxiv.org/abs/2605.24660]: function-calling accuracy depends on how many tools are shown; the paper's models are not 7 to 8B.
- **Hermes 3 specifics not found:** no Nous or Ollama source quantifying Hermes 3 accuracy against tool count. Tutorial sites claim failures above about six tools and a 2,048-token default context; no primary source, so treat as **[I]**. The Ollama default context is 4k below 24 GiB VRAM [V component-verification.md]; each tool schema costs prompt tokens, so a 20-tool server can consume a large share of 4k. Tool-schema size was not measured here.
- **Plan** **[I]**: expose 4 to 8 tools per consumer. Subsetting options (all verified above): Pipecat `tools_filter`, n8n include/exclude, Hermes `tools.include`, DSH masks, mcpvault `--read-only`, cyanheads `OBSIDIAN_READ_ONLY` and the command pair off by default, istefox per-token allowlist, gateway filtering (section 5). Of the servers, only istefox and the consumers can pick an arbitrary subset; cyanheads and mcpvault cannot, so filter on the client or in a gateway.
- Ollama's OpenAI-compatible endpoint does not support `tool_choice` [V component-verification.md], so you cannot force a tool call.

## 5. Policy enforcement patterns

### 5.1 Enforce in the Obsidian MCP server (best fit)

- cyanheads path policy (section 1.2) is the only documented per-path control among the candidates. Use one instance per policy, each with its own port and env: for example `personal` (`OBSIDIAN_READ_PATHS=Personal/`, `OBSIDIAN_READ_ONLY=true`), `machine` (`OBSIDIAN_WRITE_PATHS=Machine/`), and one per project (`OBSIDIAN_WRITE_PATHS=Projects/<name>/,Machine/` with `OBSIDIAN_DENY_PATHS=Machine/secrets/` if needed). These env values are illustrative; they follow the README's examples but I did not run them. Note a project instance that can read `Machine/` sees any cross-project learnings stored there.
- Agents on the shared network must not be able to reach the plugin directly, because its API key bypasses every instance policy **[I]**. Keep the plugin on loopback or a port not published to the agent network, and give agents only the policy instances.
- Policy is by path prefix on requests to the plugin. It does not understand frontmatter or tags, so "patterns cross project boundaries" cannot be enforced by content, only by where agents write **[I]**.

### 5.2 Enforce with the filesystem

- Mount only the permitted zone: `Personal` read-only (`:ro`), `Machine` read-write, one `Projects/<name>` per project container, and run mcpvault or an in-process server rooted there. The kernel enforces it; MCP policy bugs matter less **[I]**. It conflicts with "all access through the Obsidian MCP", and the `.obsidian` folder and cross-zone links (backlinks, search) do not span zones.

### 5.3 Gateways and proxies in front of a server

| Project | Release (2026-12-02) | What it filters | Mature? |
|---|---|---|---|
| **agentgateway** https://github.com/agentgateway/agentgateway (Linux Foundation, Apache-2.0) | v1.8.1, 2026-12-01 | CEL `mcpAuthorization` rules with `allow`, `deny`, `require`; denied tools are removed from `tools/list` and calls return `-32602`; match on `mcp.tool.name`, `mcp.tool.target`, JWT claims, request headers. **`mcp.tool.arguments` is "not set in mcpAuthorization rules"**, so no per-path rules on a `path` argument. Federates several MCP targets; stdio, SSE, Streamable HTTP | Active, 6.6k stars; README says "active development" with no stability claim; docs page I read is the "main (in dev)" tree |
| **IBM mcp-context-forge** https://github.com/IBM/mcp-context-forge (Apache-2.0) | v1.1.2, 2026-11-25 | virtual servers bundling chosen tools; plugin framework with a `tool_pre_invoke` hook that receives arguments (secondary source) and can block; RBAC; needs more infrastructure (SQLite default, Postgres and Redis for compose) | Active, 4.9k stars; heavy for one user |
| **Docker MCP Gateway** https://github.com/docker/mcp-gateway (MIT) | no GitHub release; last push 2026-11-19 | per-tool enable/disable per profile; runs catalog servers in containers; stdio default, `sse`/`streaming` for network | Needs Docker Desktop 4.59+ with MCP Toolkit, or `DOCKER_MCP_IN_CONTAINER=1` on WSL2/Docker CE per README; designed for catalog servers, not for a custom Obsidian server **[I]** |
| **MCPJungle** https://github.com/mcpjungle/MCPJungle (MPL-2.0) | 0.4.7, 2026-10-30 | tool groups exposing a subset to a client; streamable HTTP; Docker Compose | Pre-1.0 |
| **MetaMCP** https://github.com/metatool-ai/metamcp (MIT) | v2.4.22, 2025-12-19 | namespaces and tool filtering | **Archived** [V `archived: true`]; avoid |
| **mcp-proxy** https://github.com/sparfenyuk/mcp-proxy (MIT) | v0.15.2, 2026-12-01 | transport bridge only: stdio to SSE/Streamable HTTP and back; no tool filter found | Active; bridge for stdio servers |
| **supergateway** https://github.com/supercorp-ai/supergateway (MIT) | v4.4.0, 2026-12-01 | transport bridge only (stdio to SSE, WS, Streamable HTTP); default bind is every interface; no inbound auth found | Active; bridge |

- Sources for the table: the repo pages and GitHub API listed above; agentgateway rules from https://agentgateway.dev/docs/standalone/main/documentation/configuration/security/authorization/mcp-authz/ [V]; MCPJungle and Docker details from the repo pages [V, thin]; ContextForge hook details are from search snippets and an IBM-hosted example [I].
- **What no gateway gives you:** a per-path rule on tool arguments (agentgateway cannot, others not documented). Path-level policy has to live in the server (cyanheads) or the mount.
- **Where a gateway still helps** **[I]**: tool-subset filtering per consumer, a single bearer-token check in front of unauthenticated servers (mcpvault bridged by supergateway/mcp-proxy), and audit logs. Each adds a hop and another service to patch. For three consumers and a single user, client-side filters plus cyanheads policy instances is the lower-complexity option.

## Facts the design must respect

1. **[V]** No official Obsidian MCP server exists; the official CLI needs the running Windows app. https://obsidian.md/help/cli
2. **[V]** The Local REST API plugin (5.6.0) ships its own MCP endpoint (20 tools, Streamable HTTP, bearer key) with no path or tool access control. https://github.com/coddingtonbear/obsidian-local-rest-api
3. **[V]** cyanheads v3.9.0 is the only candidate with folder read/write/deny lists and a read-only switch, enforced per server instance. https://github.com/cyanheads/obsidian-mcp-server
4. **[V]** cyanheads has an official GHCR image, defaults to Streamable HTTP on 0.0.0.0 in the image, and its auth default is `none`; set `MCP_AUTH_MODE=jwt` or keep it off any shared network.
5. **[V]** The plugin's API key is full-vault authority; policy servers only restrict callers that go through them. Do not publish the plugin port to the agent network **[I]**.
6. **[V]** The plugin binds `127.0.0.1` by default; cyanheads and istefox document `host.docker.internal` for Docker Desktop. **[I]** that this works on your host; test once.
7. **[V]** The plugin's HTTPS cert is only valid for names you add under "Subject alternative names" (then regenerate); use HTTP port 27123 internally or trust the CA.
8. **[V]** REST-plugin servers stop working when Obsidian is closed; filesystem servers (mcpvault, StevenStavrakis) do not need it.
9. **[V]** mcpvault is stdio only and n8n has no stdio support, so n8n needs a bridge (supergateway or mcp-proxy) or the REST-plugin route. Pipecat, Hermes and DSH can spawn stdio servers.
10. **[V]** Pipecat 1.17 `MCPClient` supports stdio/SSE/Streamable HTTP, `tools_filter`, `tools_arguments`, and requires `mcp[cli]>=2.1.1,<3`.
11. **[V]** n8n 3.4.2 MCP Client Tool supports SSE and Streamable HTTP (default Streamable from node v1.2), with include/exclude of tools. Its docs page is stale.
12. **[V]** `hermes3:8b` on Ollama has a credible report of tool calls leaking into `content` at about six tools plus a long prompt; no source quantifies degradation versus tool count for Hermes 3. **[I]** Cap exposed tools at 4 to 8 and test with the real prompt.
13. **[V]** Security cadence is high: LRA had 4 high advisories in six months (latest fixed 2026-11-27), mcpvault had 7 (latest 2026-12-01). Pin versions and re-check advisories at deploy time.
14. **[V]** agentgateway cannot match on tool arguments in authorization rules, so no gateway offers per-path rules on tool arguments.
15. **[V]** Linux containers get file-change events only for files in the Linux filesystem; a Windows-folder vault mount gets none **[I for exact behaviour on this host]**. Avoid in-container file watchers on the vault.
16. **[I]** Simultaneous writes from Obsidian and a filesystem server are only partly guarded (mcpvault: atomic rename but no cross-process lock); prefer routing writes through the plugin (cyanheads) for the Machine and Project zones.
17. **[I]** The Personal zone is safest as read-only at both layers: `OBSIDIAN_READ_ONLY=true` on its instance, and `:ro` if any container mounts it.
18. **[V]** Nous Hermes Agent and DSH both accept an HTTP MCP URL plus headers; Hermes has no documented TLS-skip, so give it the HTTP endpoint.

## Not verified

- Whether a default-bound (127.0.0.1) Windows plugin is reachable from containers via `host.docker.internal` on this host.
- Whether Pipecat's `MCPClient` startup fails hard when the MCP server is unreachable.
- Whether cyanheads tools declare per-tool JWT scopes.
- Fix versions for the 2026-12-01 mcpvault advisories.
- Token cost of each server's tool schemas against Hermes 3's 4k default context.
- aaronsb's read-only and path permission semantics (README mentions only).
- Windows write notifications for files written from a container into the `C:\` bind mount.

## Suggestions (not done)

- A short test script in `scripts/` that checks `host.docker.internal:27123` from a container and counts the tokens of `tools/list` for each candidate would close three of the open items above.
- A second, matching update to `component-verification.md` adding `mcp` to the Pipecat extras line.
