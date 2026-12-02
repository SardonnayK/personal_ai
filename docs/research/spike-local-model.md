# WP0a spike: local-model tool calling in n8n and on `/v1`

Run on 2026-12-02 on the dev box (RTX 500 Ada, 4 GB, WSL2 + Docker Desktop). Stack: Ollama 0.40.19, n8n 3.4.2, models pulled into `ollama_models`: `hermes3:8b`, `qwen3:8b`, `qwen3:4b` (nothing else).

provisional_local_model: qwen3:8b

Why: it is the only model that clears the pass bar on both paths (29/30, 0 text leaks, same single miss on both). It needs the native thinking switch, not `/no_think` alone (U5 below). Not final: the prompt was shorter than production and latency is not valid on this box (see Validity). WP0b-target decides the final model on the 2080 Super.

## Results

30 prompts per row (10 single-tool, 10 two-step, 5 delegate, 5 no-tool), temperature 0, `num_ctx` 8192, keep-alive 30m. Pass bar: at least 27/30 correct and at most 1 text leak.

| model | path | correct | text leaks | wrong tool | bad args | median s/turn | mean s/turn | n8n overhead median s | pass |
|---|---|---|---|---|---|---|---|---|---|
| hermes3:8b | n8n | 21/30 | 0 | 3 | 4 | 12.3 | 11.8 | 0.1 (n=19) | FAIL |
| hermes3:8b | v1 | 20/30 | 0 | 5 | 2 | 12.2 | 12.2 | - | FAIL |
| qwen3:8b | n8n | 29/30 | 0 | 1 | 0 | 11.5 | 11.2 | 0.1 (n=30) | PASS |
| qwen3:8b | v1 | 29/30 | 0 | 1 | 0 | 10.7 | 10.8 | - | PASS |
| qwen3:4b | n8n | 29/30 | 0 | 1 | 0 | 85.0 | 105.2 | 1.1 (n=25) | PASS (but unusable, see below) |
| qwen3:4b | v1 | 24/30 | 7 | 4 | 2 | 98.7 | 130.7 | - | FAIL |

Column meanings:
- correct: the tool-call sequence equals the expected one and every call has valid args. Valid args means required strings are non-empty, `read_note` paths are ones the user named or a search returned, `confirm_write` uses the token the stub returned, and `delegate` names a roster agent (and the one the prompt asked for).
- wrong tool: any call outside the expected set. bad args: any call with invalid args.
- n8n overhead: webhook-to-agent seconds minus the `/v1` loop seconds for the same prompt, median over prompts where both paths made the same tool-call sequence (n in brackets). The `/v1` loop is the direct Ollama baseline: same weights, same stub results, no n8n. The overhead is about 0.1 s for the two 8B-class runs. The qwen3:4b figure is noise on top of 60 to 480 s generations.

Reader profile and the HTTP Request Tool (U12) were smoke-tested once per model on the n8n path (one search prompt each): every model called the right tool on both (`search_notes` on `spike-reader`, `http_search` on `spike-u12`). Not part of the pass bar.

### What failed

| model, path | misses (prompt id: expected, got) |
|---|---|
| hermes3:8b, n8n | 11 `search_notes,read_note` got `read_note` (guessed a path); 12 got only `search_notes`; 13 and 20 `read_note,log_today` got `read_note,write_note`; 15 right tools, wrong token; 16 only `search_notes`; 21 and 24 `delegate` with missing `agent` (args had `path` or only `task`); 30 (a joke request) called `delegate` twice |
| hermes3:8b, v1 | 11 and 12 stopped after `search_notes`; 14 skipped `read_note`; 15 wrong token; 18 swapped order; 21 to 24 (delegate prompts) called `search_notes` instead; 30 (a joke request) called `search_notes` |
| qwen3:8b, n8n and v1 | 17 `search_notes,write_note` got `search_notes,read_note,write_note` (an extra read; identical on both paths) |
| qwen3:4b, n8n | 14 added a `delegate` between `read_note` and `write_note` (481 s) |
| qwen3:4b, v1 | 1, 14, 17 extra reads or delegates; 13 and 25 bad args; 18 repeated both calls; 7 leaks, all from reasoning prose in assistant text that contains `"name":` |

hermes3:8b never leaked text; its failure is selection (stops after one step, picks `search_notes` for delegate prompts, invents args). That matches the community reports in `n8n-orchestrator.md` that 7B to 8B models drop multi-step chains.

qwen3:4b as pulled (`ollama show`: context length 262144, thinking capability, default on) is the thinking variant. `think=false` and `reasoning_effort=none` do not stop it. It writes its reasoning as plain answer text: 30 of 30 final answers on both paths are over 400 characters of "Okay, let me process this...". Median turn 85 s, worst 661 s. Not usable for voice or for short replies, whatever the tool score.

## Validity: what holds on this dev box

| Number | Valid on dev? | Why |
|---|---|---|
| Reliability (correct, leaks, wrong tool, bad args) | Yes | Same weights and quantisation as the target. Temperature 0 (greedy). `/v1` also had seed 42. The n8n Ollama node has no seed option, so n8n relies on temperature 0 alone. |
| n8n overhead (about 0.1 s) | Yes | A difference of two runs on the same box. |
| qwen3:4b vs 8B reliability comparison | Yes | Same reason as the first row. |
| Seconds per turn, any 8B model | No | `ollama ps` split on the 4 GB card: hermes3:8b 19% CPU / 81% GPU, qwen3:8b 64% CPU / 36% GPU (about 6.8 tok/s), qwen3:4b 20% CPU / 80% GPU. Offload makes 8B latency worse than on the 8 GB target. Treat the seconds as relative only. |

Limits on what the reliability numbers prove:
- The prompt was shorter than production. System prompt plus 6 tool schemas was 1,146 tokens (`usage.prompt_tokens`). Section 2.7 budgets about 3.3k to 3.9k fixed. Small-model tool calling usually degrades as the prompt grows, so these scores are an upper bound. Re-run with vault-svc assembled prompts in WP7 or at the target stage.
- One run per cell. Greedy decoding means a re-run should repeat the same answers, but only the `/v1` side has a pinned seed.
- Stub tools return fixed, small results. Real `read_note` outputs up to 4,000 characters would add context.
- No Speaches was running (the voice profile was off), so the 4 GB card held only the chat model. No contention was measured (U13 is WP0b-target).

## Assumptions

| ID | Verdict | Evidence |
|---|---|---|
| U1 | Confirmed for qwen3:8b, refuted for hermes3:8b and qwen3:4b | Results table. qwen3:8b passes on both paths with the native thinking switch. hermes3:8b fails both (21/30, 20/30). qwen3:4b passes only on n8n and is unusable. Fallback in the architecture (cloud per definition, fewer tools) applies if the target run disagrees. |
| U2 | Confirmed (not needed, but works) | The Ollama node `model` field took `={{ $('Webhook orchestrator').first().json.body.model }}` in 3.4.2 and resolved per request, so one workflow served all three models. |
| U4 | Confirmed with one nuance | n8n options `numCtx` and `keepAlive` are applied: a probe copy with `numCtx` 4096 and `keepAlive` 7m showed `context_length` 4096 and an expiry 7 minutes out in `/api/ps`. With both options absent the node sent neither (context stayed at the server default 8192, expiry 30m), so the node's displayed default of 2048 is not injected. On `/v1`, `keep_alive` in the body is honoured (a 1m probe expired in 1m), but `options.num_ctx` is ignored (context stayed 8192), so `/v1` relies on `OLLAMA_CONTEXT_LENGTH=8192` in compose. With 8192 and 30m everywhere, `runner_starts_after_warmup` was 0 for all three models: neither path forced a reload. |
| U5 | Refuted as written; fixed by a native switch | `/no_think` in the system message does not reliably switch qwen3:8b off. Probe on one delegate prompt with `think` unset: 700 tokens of reasoning (capped), no tool call. With `think=false`: 32 tokens, 8.7 s, correct `delegate`. An earlier partial run with `/no_think` only (24 n8n prompts) had median 81 s, 9 turns over 100 s and one generation past 5,600 tokens that had to be killed. Working switches: n8n Ollama node option `think: false` ("Enable Thinking" off, harmless on hermes3), and `reasoning_effort: "none"` on `/v1` (the `think` field there is ignored). `/no_think` is kept in the system message as well. qwen3:4b ignores all of these (see above). Stripping `<think>` stays as a guard; this run did not record whether any raw output contained a `<think>` tag. |
| U12 | Confirmed | `n8n-nodes-base.httpRequestTool` exists in 3.4.2 (HTTP Request node `usableAsTool`). In the harness it posted to a stub webhook on `127.0.0.1:5678` with a `$fromAI('query', ..., 'string')` body field, and all three models called it (the smoke checked the tool name, not the argument text). |

U3 and U10 were not in scope here. One related fact for U3: the system message and the prompt both came from expressions (`$json.body.system`, `$json.body.prompt`) and worked.

## Deviations from the spec

1. qwen3 models run with `/no_think` in the system message and the native think-off switch, on both paths (U5). qwen3:4b gets the same treatment although the spec only marks 8b as thinking-off; it has no effect there.
2. The n8n path has no seed (the node has no such option). Temperature 0 is set; the seed is on `/v1` only.
3. One extra file, `n8n/spike/toolcall-stub.json`: the stub workflow the 6 tool nodes call (and the echo webhook for U12). One shared stub workflow switches on a fixed `tool` input rather than six workflows.
4. `scripts/spike/toolcall_v1.py` also holds the n8n client, the scorer and the summary (subcommands `run --path v1|n8n` and `summarize`), to avoid more files.
5. `write_note` stub returns a confirmation token only for a path ending `dentist.md` (pretending that file exists), so the single-write prompts are not asked to confirm.
6. The shared tool nodes feed both the orchestrator and reader agents (reader reuses `search_notes` and `read_note`, plus `list_notes`); the U12 agent is a third webhook in the same workflow.
7. System prompt is 1,146 tokens with schemas, below the 2.7 budget (see Limits).
8. Speaches was not running, so it was not stopped.

## Run it

```
bash scripts/spike/toolcall.sh --models hermes3:8b,qwen3:8b,qwen3:4b    # about 3 hours on the dev box, mostly qwen3:4b
bash scripts/spike/toolcall.sh --models qwen3:8b --limit 6              # quick smoke
```

The script starts `ollama`, `n8n` and `n8n-proxy` with `docker-compose.spike.yml` (which only mounts `n8n/spike` into n8n), runs `scripts/setup-n8n.sh`, imports an Ollama credential holding only the base URL `http://ollama:11434`, imports and publishes the two spike workflows, then runs the matrix. Results go to `$SPIKE_OUT` (default `scripts/spike/results`). The exit code reports that the matrix completed, not the pass bar. Models must already be pulled; the script never pulls.
