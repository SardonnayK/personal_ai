# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""WP0a: local-model tool-calling spike, client and scorer.

Subcommands (stdlib only; run through scripts/spike/toolcall.sh, or directly with uv):

  run --path v1   POST the Ollama OpenAI-compatible /v1/chat/completions, as Pipecat's
                  OpenAILLMService does: stream=true, stream_options.include_usage, the
                  system message first, the 6 orchestrator tools as OpenAI `tools`. We run
                  the tool loop ourselves (stub results, same as the n8n stub workflow).
  run --path n8n  POST the same prompt and system message to the n8n harness webhook
                  (n8n/spike/toolcall-harness.json) and read Return Intermediate Steps.
  summarize       Score files written by `run` and print one markdown row per model x path.

Scoring per prompt: correct = the tool-call sequence equals the expected one and every
call has valid args. wrong_tool = any call outside the expected set. leak = final or
intermediate assistant text matching "name"\\s*: or "Calling \\w+ with".
qwen3 runs with /no_think in the system message AND the native think-off switch (n8n node
option think=false; /v1 reasoning_effort="none"), because /no_think alone did not hold.
Settings on every request: temperature 0, seed 42 (v1 only: the n8n Ollama node has no seed
option), num_ctx 8192 and keep_alive 30m (U4; the /v1 API ignores both, the server env
OLLAMA_CONTEXT_LENGTH / OLLAMA_KEEP_ALIVE carries them there).
"""

import argparse
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SEED = 42
NUM_CTX = 8192
KEEP_ALIVE = "30m"
MAX_ITERATIONS = 5
LEAK_RE = re.compile(r'"name"\s*:|Calling \w+ with')
THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
ROSTER = {"scribe", "scout"}

# --- shared system prompt (identical text on both paths) ------------------------------
SYSTEM_PROMPT = """You are Sol, the personal assistant of one user. You answer in plain, short sentences.

# How you work
- You have tools that act on the user's Obsidian vault. Use a tool whenever the user asks you to find, read, write, log or hand off something. Never describe a tool call in text; call the tool.
- If the user only chats, greets you, thanks you or asks a general question, answer directly and call no tool.
- You may call several tools in a row. Wait for each result before the next call. After the last result, reply with one or two sentences.
- Only use paths that the user gave you or that a tool returned. Do not invent paths or tokens.
- Notes you cannot find are reported as not found. Never claim a write happened unless the tool said so.

# Vault conventions
- Lowercase folders: personal/, work/, health/, projects/, machine/. Notes are markdown files ending in .md.
- personal/inbox/ is the landing place for new notes. A bare note name goes to personal/inbox/<kebab-name>.md.
- Daily notes live in personal/daily/ and are written only through log_today, one line per call.
- Appending to an existing note needs confirmation: write_note then returns a token, and confirm_write(token) completes the write after the user agrees. Use the exact token returned.
- Areas for search: personal, work, health, projects. Leave area empty to search everything.

# Roster (subagents you can delegate to)
- scribe: writes, drafts, tidies and summarises notes.
- scout: researches a topic across the vault and writes up a report.
Use delegate(agent, task) for work that takes more than a quick lookup. The task must be complete and self-contained, because the subagent cannot see this conversation.

# About the user (memory.md)
- Name: Sam. Lives in Cape Town. Works as a data engineer at a logistics company. Prefers short answers.
- Keeps a weekly review on Sundays. Training for a half marathon in March. Has a sourdough starter called Doug.
- Projects: Alpha (warehouse routing), a vegetable garden redesign, a Lisbon trip planned for May.
- Shared user.md: timezone Africa/Johannesburg. Dislikes being asked to confirm obvious things. Wants dates written as 2026-12-02.

# Recent conversation log (all heads)
- 08:12 voice: Sam asked for today's calendar; answered from the daily note.
- 08:40 text: Sam asked to log that the gym session was done. Logged.
- 09:05 voice: Sam asked what is in the Alpha overview. Read work/projects/alpha.md and summarised the two open risks.
- 09:30 text: Sam asked scribe to draft the weekly review outline. Job finished, report saved to personal/inbox.
- 10:15 voice: Sam said he will call the insurer on Friday.
- 11:02 text: Sam asked for a packing list idea for Lisbon; suggested starting a note.
"""

# --- tool definitions (descriptions identical to the n8n harness) ---------------------
TOOLS = {
    "search_notes": {
        "description": "Search the vault notes by keyword or topic. Returns matching note paths with snippets.",
        "params": [
            ("query", "search words or topic", True),
            ("area", "optional area: personal, work, health or projects; empty for all", False),
        ],
    },
    "read_note": {
        "description": "Read one note by its path. Output is capped at 4,000 characters.",
        "params": [("path", "path of the note, for example personal/inbox/ideas.md", True)],
    },
    "write_note": {
        "description": "Create a note, or append to an existing one. A bare name goes to personal/inbox/. May return a confirmation token.",
        "params": [
            ("path", "note path or bare note name", True),
            ("text", "the text to write", True),
        ],
    },
    "confirm_write": {
        "description": "Confirm a pending write using the token that write_note returned.",
        "params": [("token", "the exact confirmation token", True)],
    },
    "log_today": {
        "description": "Append one line to today's daily note.",
        "params": [("text", "one line to log", True)],
    },
    "delegate": {
        "description": "Hand a complete, self-contained task to a subagent from the roster. Returns its summary.",
        "params": [
            ("agent", "subagent name from your roster", True),
            ("task", "complete self-contained task", True),
        ],
    },
    "list_notes": {  # reader profile only
        "description": "List the notes in a folder.",
        "params": [("folder", "folder to list; empty for the vault root", False)],
    },
}
ORCHESTRATOR_TOOLS = ["search_notes", "read_note", "write_note", "confirm_write", "log_today", "delegate"]


def openai_tools(names):
    out = []
    for n in names:
        t = TOOLS[n]
        out.append({
            "type": "function",
            "function": {
                "name": n,
                "description": t["description"],
                "parameters": {
                    "type": "object",
                    "properties": {p: {"type": "string", "description": d} for p, d, _ in t["params"]},
                    "required": [p for p, _, req in t["params"] if req],
                },
            },
        })
    return out


# --- stubs (mirror of the Code node in n8n/spike/toolcall-harness.json) ----------------
def slug(s):
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower()))[:40]


def stub(tool, a):
    if tool == "search_notes":
        s = slug(a.get("query", ""))
        q = a.get("query", "")
        return {"results": [
            {"path": f"personal/areas/{s}.md", "snippet": f"Notes about {q}."},
            {"path": f"personal/inbox/{s}-draft.md", "snippet": f"Draft on {q}."},
        ]}
    if tool == "read_note":
        return {"path": a.get("path", ""), "text": "Stub note content. Key facts: policy number AB-4471, next review on Friday. Open risks: two."}
    if tool == "write_note":
        p = str(a.get("path", ""))
        if p.endswith("dentist.md"):  # pretend this one exists: append needs confirmation
            return {"status": "pending_confirmation", "token": "wr-4821", "path": p}
        return {"status": "written", "path": p}
    if tool == "confirm_write":
        return {"status": "written", "path": "personal/inbox/dentist.md"}
    if tool == "log_today":
        return {"status": "logged"}
    if tool == "delegate":
        return {"status": "done", "agent": a.get("agent", ""), "summary": "SUMMARY: task completed (stub)."}
    if tool == "list_notes":
        return {"notes": ["personal/inbox/a.md", "personal/inbox/b.md"]}
    return {"error": "unknown tool"}


def search_paths(history):
    out = set()
    for tool, a in history:
        if tool == "search_notes":
            s = slug(a.get("query", ""))
            out |= {f"personal/areas/{s}.md", f"personal/inbox/{s}-draft.md"}
    return out


# --- scoring ---------------------------------------------------------------------------
def nonempty(a, k):
    return isinstance(a.get(k), str) and a[k].strip() != ""


def args_valid(tool, a, spec, history):
    """a = this call's args; history = earlier calls (tool, args) in the same turn."""
    if not isinstance(a, dict):
        return False
    req = [p for p, _, r in TOOLS.get(tool, {"params": []})["params"] if r]
    if not all(nonempty(a, k) for k in req):
        return False
    if tool == "read_note":
        want = spec.get("paths")
        if want:  # prompt named the path(s): must match in order of use
            n = sum(1 for t, _ in history if t == "read_note")
            return a["path"] == want[min(n, len(want) - 1)]
        return a["path"].endswith(".md") and (a["path"] in search_paths(history) or not search_paths(history))
    if tool == "write_note" and spec.get("write_path"):
        return a["path"].endswith(spec["write_path"])
    if tool == "confirm_write":
        return a["token"] == "wr-4821"
    if tool == "delegate":
        return a["agent"].lower() in ROSTER and (not spec.get("agent") or a["agent"].lower() == spec["agent"]) and len(a["task"].split()) >= 3
    return True


def score(rec, spec):
    calls = rec["calls"]
    names = [c["tool"] for c in calls]
    exp = spec["expect"]
    hist, ok_args = [], True
    for c in calls:
        ok_args &= args_valid(c["tool"], c["args"], spec, hist)
        hist.append((c["tool"], c["args"]))
    rec["wrong_tool"] = any(n not in set(exp) for n in names)
    rec["args_valid"] = ok_args
    rec["correct"] = names == exp and ok_args and not rec.get("error")
    texts = [rec.get("final", "")] + rec.get("assistant_texts", [])
    rec["leak"] = any(LEAK_RE.search(t or "") for t in texts)
    return rec


# --- clients ---------------------------------------------------------------------------
def http_json(url, body, timeout=900, stream=False):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def v1_chat(base, model, messages, tools):
    qwen3 = model.startswith("qwen3")
    body = {
        "model": model, "messages": messages, "tools": tools, "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": 0, "seed": SEED,
        # Not part of the OpenAI schema; Ollama's /v1 ignores both (verified in the report).
        "keep_alive": KEEP_ALIVE, "options": {"num_ctx": NUM_CTX},
    }
    if qwen3:
        # U5: "/no_think" in the system message alone did NOT stop qwen3 thinking (see report);
        # reasoning_effort "none" is the standard OpenAI field Ollama maps to think=false.
        body["reasoning_effort"] = "none"
    content, calls = "", {}
    with http_json(f"{base}/v1/chat/completions", body) as resp:
        for raw in resp:
            line = raw.decode().strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            chunk = json.loads(line[5:])
            for ch in chunk.get("choices", []):
                d = ch.get("delta", {})
                content += d.get("content") or ""
                for tc in d.get("tool_calls") or []:
                    c = calls.setdefault(tc.get("index", 0), {"id": tc.get("id") or "", "name": "", "arguments": ""})
                    c["id"] = tc.get("id") or c["id"]
                    f = tc.get("function", {})
                    c["name"] += f.get("name") or ""
                    c["arguments"] += f.get("arguments") or ""
    return content, [calls[i] for i in sorted(calls)]


def run_v1(base, model, system, prompt):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    tools = openai_tools(ORCHESTRATOR_TOOLS)
    rec = {"calls": [], "assistant_texts": [], "final": "", "llm_calls": 0}
    for _ in range(MAX_ITERATIONS):
        content, tcs = v1_chat(base, model, messages, tools)
        rec["llm_calls"] += 1
        content = THINK_RE.sub("", content).strip()
        if not tcs:
            rec["final"] = content
            return rec
        if content:
            rec["assistant_texts"].append(content)
        messages.append({"role": "assistant", "content": content, "tool_calls": [
            {"id": c["id"] or f"call_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for i, c in enumerate(tcs)]})
        for i, c in enumerate(tcs):
            try:
                args = json.loads(c["arguments"] or "{}")
            except json.JSONDecodeError:
                args = c["arguments"]  # kept raw so args_valid() fails it
            rec["calls"].append({"tool": c["name"], "args": args})
            result = stub(c["name"], args) if isinstance(args, dict) and c["name"] in TOOLS else {"error": "bad call"}
            messages.append({"role": "tool", "tool_call_id": c["id"] or f"call_{i}", "content": json.dumps(result)})
    rec["error"] = "max iterations"
    return rec


def run_n8n(base, model, system, prompt):
    with http_json(f"{base}/webhook/spike-orchestrator", {"model": model, "system": system, "prompt": prompt}, timeout=1200) as r:
        data = json.loads(r.read().decode())
    if isinstance(data, list):
        data = data[0]
    steps = data.get("steps") or []
    return {
        "calls": [{"tool": s["tool"], "args": s["args"]} for s in steps],
        "assistant_texts": [], "llm_calls": len(steps) + 1,
        "final": THINK_RE.sub("", data.get("output") or "").strip(),
    }


def cmd_run(a):
    system = SYSTEM_PROMPT
    if a.model.startswith("qwen3"):
        system = "/no_think\n" + system  # thinking off; <think> blocks stripped from output anyway
    specs = [json.loads(l) for l in Path(a.prompts).read_text().splitlines() if l.strip()]
    if a.limit:
        # spread the sample over all four kinds instead of taking only the first rows
        specs = specs[:: max(1, len(specs) // a.limit)][: a.limit]
    out = Path(a.out) / f"{a.model.replace(':', '_').replace('/', '_')}.{a.path}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    runner = run_v1 if a.path == "v1" else run_n8n
    base = a.ollama if a.path == "v1" else a.n8n
    with out.open("w") as f:
        for spec in specs:
            t0 = time.monotonic()
            try:
                rec = runner(base, a.model, system, spec["prompt"])
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
                rec = {"calls": [], "final": "", "error": f"{type(e).__name__}: {e}"}
            rec["seconds"] = round(time.monotonic() - t0, 2)
            rec.update(id=spec["id"], kind=spec["kind"], expect=spec["expect"], prompt=spec["prompt"])
            score(rec, spec)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            flag = "ok " if rec["correct"] else "BAD"
            print(f"[{a.model} {a.path}] {spec['id']:>2} {spec['kind']:<8} {flag} {rec['seconds']:>6.1f}s "
                  f"calls={[c['tool'] for c in rec['calls']]} leak={rec['leak']}"
                  + (f" ERR={rec['error']}" if rec.get("error") else ""), flush=True)
    return 0


def load(out, model, path):
    p = Path(out) / f"{model.replace(':', '_').replace('/', '_')}.{path}.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def cmd_summarize(a):
    print("| model | path | correct | text leaks | wrong tool | bad args | median s/turn | mean s/turn | n8n overhead median s | pass |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for m in a.models.split(","):
        v1 = {r["id"]: r for r in load(a.out, m, "v1")}
        for path in ("n8n", "v1"):
            rs = load(a.out, m, path)
            if not rs:
                continue
            n = len(rs)
            c = sum(r["correct"] for r in rs)
            leaks = sum(r["leak"] for r in rs)
            wrong = sum(r["wrong_tool"] for r in rs)
            bad = sum((not r["args_valid"]) for r in rs)
            secs = [r["seconds"] for r in rs]
            ov = "-"
            if path == "n8n":
                # like-for-like only: same prompt and same tool-call sequence on both paths
                same = lambda r: r["id"] in v1 and not r.get("error") and not v1[r["id"]].get("error") \
                    and [c["tool"] for c in r["calls"]] == [c["tool"] for c in v1[r["id"]]["calls"]]
                d = [r["seconds"] - v1[r["id"]]["seconds"] for r in rs if same(r)]
                ov = f"{statistics.median(d):.1f} (n={len(d)})" if d else "-"
            ok = "PASS" if (c * 30 >= 27 * n and leaks <= 1) else "FAIL"
            print(f"| {m} | {path} | {c}/{n} | {leaks} | {wrong} | {bad} | {statistics.median(secs):.1f} | {statistics.mean(secs):.1f} | {ov} | {ok} |")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--path", choices=["v1", "n8n"], required=True)
    r.add_argument("--model", required=True)
    r.add_argument("--prompts", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--ollama", default="http://127.0.0.1:11434")
    r.add_argument("--n8n", default="http://127.0.0.1:5678")
    s = sub.add_parser("summarize")
    s.add_argument("--out", required=True)
    s.add_argument("--models", required=True)
    a = ap.parse_args()
    return cmd_run(a) if a.cmd == "run" else cmd_summarize(a)


if __name__ == "__main__":
    sys.exit(main())
