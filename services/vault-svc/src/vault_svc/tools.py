"""Agent tools (``POST /tools/*``) plus the system operations that share their rules.

Tool rights come from the caller's profile (``data/tool-profiles.json``, a copy of the normative
``config/tool-profiles.json``) and from ``ZonePolicy``; the caller identity is fixed by the
transport (token pinning, canvas headers), never by the model.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .agents import Agent, Snapshot, split_frontmatter
from .policy import (
    MAX_GRANT_PATHS,
    MAX_READ_CHARS,
    Actor,
    Decision,
    Grant,
    GrantStore,
    Vault,
    VaultError,
    ZonePolicy,
    check_text,
    is_named,
)
from .prompts import _data
from .search import SearchService
from .turns import TurnLog, one_line

PROFILE_TOOLS: dict[str, set[str]] = {
    profile: {t["name"] for t in tools}
    for profile, tools in json.loads(_data("tool-profiles.json")).items()
    if isinstance(tools, list)
}
MEMORY_MAX_CHARS = 2200
USER_MAX_CHARS = 1400
CONFIRM_MAX_TURNS = 3
_AFFIRM = re.compile(
    r"^\W*(?:ok(?:ay)?[\s,]+)?(yes|yeah|yep|sure|do it|go ahead|confirm|please do)\b", re.IGNORECASE
)
_NEGATE = re.compile(r"\b(no|not|don'?t|stop|cancel|wait)\b", re.IGNORECASE)
_SESSION_SOURCE = {"voice": "voice", "chat": "chat", "tg": "telegram"}
_SOURCES = {"voice", "chat", "telegram", "schedule", "n8n-webhook"}
_CONSOLIDATED = re.compile(r"consolidated through (\d{4}-\d{2}-\d{2})")
_TEXT_CAP = 30_000


@dataclass(frozen=True)
class CallCtx:
    actor: Actor
    session: str | None = None
    job: str | None = None
    source: str | None = None
    grant_id: str | None = None
    system: bool = False  # the token carries the system scope


@dataclass
class _Confirmation:
    agent: str
    session: str
    path: str
    text: str
    mode: str
    seq: int


def kebab(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def source_of(ctx: CallCtx) -> str:
    if ctx.source in _SOURCES:
        return ctx.source  # type: ignore[return-value]
    session = ctx.session or ""
    if session == "schedule":
        return "schedule"
    return _SESSION_SOURCE.get(session.split(":", 1)[0], "n8n-webhook")


def is_affirmative(text: str) -> bool:
    return bool(_AFFIRM.search(text)) and not _NEGATE.search(text)


class Tools:
    def __init__(
        self,
        vault: Vault,
        policy: ZonePolicy,
        grants: GrantStore,
        turns: TurnLog,
        search: SearchService,
        snapshot: Callable[[], Snapshot],
        clock: Callable[[], datetime],
    ) -> None:
        self.vault = vault
        self.policy = policy
        self.grants = grants
        self.turns = turns
        self.search = search
        self._snapshot = snapshot
        self._clock = clock
        self._lock = threading.RLock()
        self._confirms: dict[str, _Confirmation] = {}

    # -- guards --------------------------------------------------------------------------

    def _ensure(self, ctx: CallCtx, tool: str) -> None:
        if tool in PROFILE_TOOLS.get(ctx.actor.profile, set()):
            return
        if tool == "log_today" and ctx.system:
            return
        raise VaultError(
            "forbidden_scope", f"The {ctx.actor.profile} profile has no tool '{tool}'."
        )

    def _agent(self, name: str) -> Agent:
        agent = self._snapshot().agents.get(name)
        if agent is None:
            roster = [a.name for a in self._snapshot().roster()]
            raise VaultError("agent_not_found", f"No agent named '{name}'.", {"roster": roster})
        return agent

    # -- read tools ----------------------------------------------------------------------

    def search_notes(self, ctx: CallCtx, query: str, area: str = "") -> dict[str, object]:
        self._ensure(ctx, "search_notes")
        backend, hits = self.search.search(query, area)
        return {
            "backend": backend,
            "results": [
                {"path": h.path, "title": h.title, "snippet": h.snippet, "score": round(h.score, 3)}
                for h in hits
            ],
        }

    def read_note(self, ctx: CallCtx, path: str) -> dict[str, object]:
        self._ensure(ctx, "read_note")
        text, truncated = self.vault.read(path, MAX_READ_CHARS)
        return {"path": self.vault.normalize(path), "text": text, "truncated": truncated}

    def list_notes(self, ctx: CallCtx, folder: str = "") -> dict[str, object]:
        self._ensure(ctx, "list_notes")
        return {"folder": folder, "notes": self.vault.list(folder)}

    # -- write tools ---------------------------------------------------------------------

    def write_note(
        self, ctx: CallCtx, path: str, text: str, mode: str = "append"
    ) -> dict[str, object]:
        self._ensure(ctx, "write_note")
        check_text(text)
        rel = path.strip()
        if rel and not re.search(r"[\\/]", rel):
            if "~" in rel or ".." in rel:
                raise VaultError("invalid_request", "'~' and '..' are not allowed in names.")
            rel = f"personal/inbox/{kebab(rel.removesuffix('.md')) or 'note'}.md"
        with self._lock:
            decision = self.policy.decide(
                ctx.actor, rel, mode, grant=self.grants.get(ctx.grant_id), job=ctx.job
            )
            if decision.action == "confirm":
                if not ctx.session:
                    raise VaultError("invalid_request", "X-Session is required for confirmations.")
                token = secrets.token_urlsafe(9)
                self._confirms[token] = _Confirmation(
                    ctx.actor.name,
                    ctx.session,
                    decision.path,
                    text,
                    mode,
                    self.turns.last_seq(ctx.session),
                )
                return {
                    "status": "needs_confirmation",
                    "path": decision.path,
                    "token": token,
                    "expires_in_turns": CONFIRM_MAX_TURNS,
                }
            return self._apply(ctx, decision, text)

    def confirm_write(self, ctx: CallCtx, token: str) -> dict[str, object]:
        self._ensure(ctx, "confirm_write")
        with self._lock:
            conf = self._confirms.get(token)
            if conf is None or conf.session != (ctx.session or "") or conf.agent != ctx.actor.name:
                raise VaultError("not_found", "Unknown confirmation token.")
            since = self.turns.user_turns_since(conf.session, conf.seq)
            if len(since) > CONFIRM_MAX_TURNS:
                del self._confirms[token]
                raise VaultError("confirmation_invalid", "The confirmation expired.")
            if not since:
                raise VaultError(
                    "confirmation_invalid", "Ask the owner and wait for a yes in a new turn."
                )
            if not is_affirmative(since[-1].text):
                raise VaultError("confirmation_invalid", "The owner's last turn is not a yes.")
            decision = self.policy.decide(
                ctx.actor, conf.path, conf.mode, confirmed=True, job=ctx.job
            )
            result = self._apply(ctx, decision, conf.text)
            del self._confirms[token]
            return result

    def _apply(self, ctx: CallCtx, decision: Decision, text: str) -> dict[str, object]:
        if decision.action == "create":
            path = self.vault.create(
                decision.path, self._with_frontmatter(ctx, decision.path, text)
            )
            return {"status": "created", "path": path}
        if decision.action == "replace":
            return {"status": "replaced", "path": self.vault.replace(decision.path, text)}
        return {"status": "appended", "path": self.vault.append(decision.path, text)}

    def _with_frontmatter(self, ctx: CallCtx, path: str, text: str) -> str:
        parts = split_frontmatter(text)
        body = parts[1].lstrip("\n") if parts else text
        low = path.casefold()
        kind = "note"
        if low.startswith("personal/inbox/"):
            kind = "capture"
        elif low.startswith("project/_patterns/"):
            kind = "pattern"
        fm = [
            "---",
            f"created: {self._clock():%Y-%m-%d}",
            f"source: {source_of(ctx)}",
            f"agent: {ctx.actor.name}",
            f"type: {kind}",
        ]
        if ctx.job:
            fm.append(f"job: {ctx.job}")
        fm.append("---")
        return "\n".join(fm) + "\n" + body

    def log_today(self, ctx: CallCtx, text: str) -> dict[str, object]:
        self._ensure(ctx, "log_today")
        check_text(text)
        now = self._clock()
        rel = f"personal/daily/{now:%Y-%m-%d}.md"
        line = f"- {now:%H:%M} · {ctx.actor.name} ({source_of(ctx)}): {one_line(text)}"
        if ctx.job:
            line += f" (job {ctx.job})"
        with self._lock:
            if not self.vault.is_file(rel):
                head = (
                    f"---\ndate: {now:%Y-%m-%d}\ntype: daily\n---\n# {now:%Y-%m-%d}\n\n## log\n\n"
                )
                self.vault.create(rel, head)
            return {"path": self.vault.append(rel, line)}

    # -- system operations ---------------------------------------------------------------

    def append_journal(
        self, name: str, text: str, job: str | None = None, path: str | None = None
    ) -> dict[str, object]:
        agent = self._agent(name)
        now = self._clock()
        line = f"- {now:%H:%M} · {one_line(text)}"
        if path:
            line += f" [[{path}]]"
        if job:
            line += f" (job {job})"
        with self._lock:
            rel = f"machine/agents/{agent.name}/journal/{now:%Y-%m-%d}.md"
            return {"path": self.vault.append_or_create(rel, line)}

    def write_report(
        self,
        agent: str,
        job: str,
        source: str,
        title: str,
        text: str,
        agent_version: int | None = None,
    ) -> dict[str, object]:
        ag = self._agent(agent)
        check_text(text)
        now = self._clock()
        slug = kebab(title)[:40].strip("-") or "report"
        base = f"personal/inbox/{now:%Y%m%d-%H%M}-{ag.name}-{slug}"
        fm = [
            "---",
            f"created: {now:%Y-%m-%d}",
            f"source: {source}",
            f"agent: {ag.name}",
            f"agent_version: {agent_version or ag.meta.version}",
            "type: report",
            f"job: {job}",
            "---",
        ]
        with self._lock:
            rel, n = f"{base}.md", 2
            while self.vault.is_file(rel):
                rel, n = f"{base}-{n}.md", n + 1
            return {"path": self.vault.create(rel, "\n".join(fm) + "\n" + text)}

    def create_grant(
        self, agent: str, job_id: str, session_id: str, turn_id: str, paths: list[str]
    ) -> Grant:
        ag = self._agent(agent)
        if not ag.meta.enabled or ag.meta.tool_profile != "writer":
            raise VaultError("grant_denied", f"{agent} is not an enabled writer.")
        if not 1 <= len(paths) <= MAX_GRANT_PATHS:
            raise VaultError("invalid_request", f"Between 1 and {MAX_GRANT_PATHS} paths.")
        turn = self.turns.turn(turn_id)
        if turn is None or turn.role != "user" or turn.session != session_id:
            raise VaultError(
                "grant_denied", "No such user turn in that session.", {"turn_id": turn_id}
            )
        bad: list[str] = []
        clean: list[str] = []
        for p in paths:
            try:
                norm = self.vault.normalize(p)
            except VaultError:
                bad.append(p)
                continue
            if (
                norm.startswith("personal/")
                and self.vault.is_file(norm)
                and is_named(norm, turn.text)
            ):
                clean.append(norm)
            else:
                bad.append(p)
        if bad:
            raise VaultError(
                "grant_denied",
                "Paths must be existing personal notes named in the user's turn.",
                {"paths": bad},
            )
        return self.grants.issue(ag.name, job_id, session_id, turn_id, clean)

    def put_memory(self, name: str, text: str, through: date) -> dict[str, object]:
        agent = self._agent(name)
        if len(text) > MEMORY_MAX_CHARS:
            raise VaultError(
                "invalid_request", f"memory.md is limited to {MEMORY_MAX_CHARS} characters."
            )
        base = f"machine/agents/{agent.name}"
        now = self._clock()
        with self._lock:
            old = self.vault.read_if_exists(f"{base}/memory.md")
            if old:
                self.vault.replace(f"{base}/memory.prev.md", old)
            path = self.vault.replace(f"{base}/memory.md", text)
            self.vault.append_or_create(
                f"{base}/journal/{now:%Y-%m-%d}.md",
                f"- {now:%H:%M} · consolidated through {through}",
            )
        return {"path": path, "chars": len(text)}

    def put_user(self, text: str) -> dict[str, object]:
        if len(text) > USER_MAX_CHARS:
            raise VaultError(
                "invalid_request", f"user.md is limited to {USER_MAX_CHARS} characters."
            )
        with self._lock:
            return {"path": self.vault.replace("machine/shared/user.md", text), "chars": len(text)}

    def consolidation_input(self, name: str) -> dict[str, object]:
        agent = self._agent(name)
        base = f"machine/agents/{agent.name}"
        journals = self._dated(f"{base}/journal")
        through = [
            date.fromisoformat(m.group(1))
            for _, rel in journals
            for m in _CONSOLIDATED.finditer(self.vault.read_if_exists(rel))
        ]
        if through:
            since = max(through) + timedelta(days=1)
        else:
            since = journals[0][0] if journals else self._clock().date()
        journal_parts = []
        for day, rel in journals:
            if day < since:
                continue
            lines = [
                ln
                for ln in self.vault.read_if_exists(rel).splitlines()
                if ln.strip() and not _CONSOLIDATED.search(ln)
            ]
            if lines:
                journal_parts.append(f"## {day}\n" + "\n".join(lines))
        is_orch = agent.meta.role == "orchestrator"
        log = None
        if is_orch:
            log_parts = [
                f"## {day}\n{self.vault.read_if_exists(rel).strip()}"
                for day, rel in self._dated(f"{base}/log")
                if day >= since
            ]
            log = "\n".join(log_parts)[-_TEXT_CAP:]
        return {
            "agent": agent.name,
            "memory": self.vault.read_if_exists(f"{base}/memory.md"),
            "journal": "\n".join(journal_parts)[-_TEXT_CAP:],
            "log": log,
            "user": self.vault.read_if_exists("machine/shared/user.md") if is_orch else None,
            "since": since.isoformat(),
        }

    def _dated(self, folder: str) -> list[tuple[date, str]]:
        try:
            entries = self.vault.list(folder, limit=100_000)
        except VaultError:
            return []
        out = []
        for rel in entries:
            stem = rel.rsplit("/", 1)[-1].removesuffix(".md")
            try:
                out.append((date.fromisoformat(stem), rel))
            except ValueError:
                continue
        return sorted(out)
