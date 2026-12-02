"""Prompt assembly and budgets (agent-v1.md section 6). Every part is capped in code.

Stable parts come first (base, rules, definition, memory, roster) so the model's prefix cache
survives between turns; the volatile parts (log tail, pending block) come last.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from importlib import resources

from .agents import Agent, Snapshot
from .pending import PendingStore
from .policy import Vault
from .turns import TurnLog

# token caps per part: (voice, text-local, subagent-local)
BUDGET = {
    "base": (150, 150, 200),
    "conventions": (200, 200, 250),
    "definition": (400, 400, 1200),
    "memory": (550, 550, 550),
    "user": (350, 350, 0),
    "index": (0, 0, 375),
    "log": (600, 1200, 0),
    "roster": (100, 100, 0),
}
CLOUD_LOG_TOKENS = 4000
TOOL_SCHEMA_TOKENS = {"voice": 800, "text": 800, "subagent": 700}

CONFIRM_RULE = (
    "When write_note returns needs_confirmation, put its confirm_prompt to the owner exactly "
    "as given and nothing else, then wait for their answer."
)

BASE_VOICE = (
    "You are speaking aloud: reply in one to three short sentences of plain words, no lists, "
    "markdown or emoji. Never invent what a note says. If a 'Pending results' section is "
    "present, those background jobs finished and the owner has not heard them. Bring one up "
    "only when the talk touches it or offers a natural transition; never interrupt the current "
    "thread. When you tell the owner about one, end that reply with [delivered:<id>]. "
    + CONFIRM_RULE
)
BASE_TEXT = (
    "You are replying in a text chat. Be brief and plain. Never invent what a note says. If a "
    "'Pending results' section is present, those background jobs finished and the owner has not "
    "seen them. Mention one when it fits the conversation, without derailing it, and end that "
    "reply with [delivered:<id>]. " + CONFIRM_RULE
)
BASE_SUBAGENT = (
    "You are a subagent doing one self-contained task for the owner's assistant. Use your tools; "
    "never invent what a note says. Write only where your rules allow. Finish with one line: "
    "SUMMARY: <at most two plain sentences, no markdown>."
)

_MARKER = "\n[truncated]"


def clip(text: str, tokens: int, marker: str = "") -> str:
    limit = tokens * 4
    if len(text) <= limit:
        return text
    return text[: limit - len(marker)].rstrip() + marker


def _data(name: str) -> str:
    return resources.files("vault_svc").joinpath("data", name).read_text(encoding="utf-8")


@dataclass(frozen=True)
class AssembledPrompt:
    system_message: str
    pending_ids: list[str]


class PromptAssembler:
    def __init__(
        self,
        vault: Vault,
        turns: TurnLog,
        pending: PendingStore,
        clock: Callable[[], datetime],
    ) -> None:
        self.vault = vault
        self.turns = turns
        self.pending = pending
        self._clock = clock
        self.conventions = _data("conventions.md").strip()

    def assemble(
        self,
        snap: Snapshot,
        agent: Agent,
        instance: str,
        model: str = "local",
    ) -> AssembledPrompt:
        col = {"voice": 0, "text": 1, "subagent": 2}[instance]
        cap = {k: v[col] for k, v in BUDGET.items()}
        meta = agent.meta
        cloud = model == "cloud" and instance != "voice"
        now = self._clock()
        base = {"voice": BASE_VOICE, "text": BASE_TEXT, "subagent": BASE_SUBAGENT}[instance]
        parts = [
            f"{clip(base, cap['base'])}\nToday is {now:%A %Y-%m-%d}, {now:%H:%M} ({now:%Z}).",
            "## vault rules\n" + clip(self.conventions, cap["conventions"]),
        ]

        header = f"You are {meta.display_name} ({meta.name}@{meta.version}), role {meta.role}."
        use_brief = instance != "subagent" and not cloud
        body = agent.voice_brief if use_brief else agent.body
        definition = f"{header}\n{body}"
        if not cloud:
            definition = clip(
                definition, cap["definition"], _MARKER if instance == "subagent" else ""
            )
        parts.append(f"## who you are\n{definition}")

        mem = self._own(agent.name, "memory.md")
        if mem:
            parts.append("## your memory\n" + clip(mem, cap["memory"]))
        if instance == "subagent":
            idx = self._own(agent.name, "index.md")
            if idx:
                parts.append("## your index\n" + clip(idx, cap["index"]))
            return AssembledPrompt("\n\n".join(parts), [])

        user = self.vault.read_if_exists("machine/shared/user.md")
        if user.strip():
            parts.append("## about the owner\n" + clip(user, cap["user"]))
        roster = _roster(snap, cap["roster"] * 4)
        if roster:
            parts.append("## roster (delegate to these)\n" + roster)

        pending_text, ids, _ = self.pending.block()
        log_tokens = CLOUD_LOG_TOKENS if cloud else cap["log"]
        tail = self.turns.tail(agent.name, log_tokens, set(self.pending.pending_ids()))
        if tail:
            parts.append("## recent conversation (all heads)\n" + tail)
        if pending_text:
            parts.append("## Pending results\n" + pending_text)
        return AssembledPrompt("\n\n".join(parts), ids)

    def _own(self, name: str, filename: str) -> str:
        return self.vault.read_if_exists(f"machine/agents/{name}/{filename}").strip()


def _roster(snap: Snapshot, chars: int) -> str:
    agents = snap.roster()
    if not agents:
        return ""
    per_line = max(chars // len(agents), 24)
    lines = []
    for a in agents:
        line = f"- {a.name}: {a.meta.description}"
        lines.append(line if len(line) <= per_line else line[: per_line - 1].rstrip() + "…")
    return "\n".join(lines)
