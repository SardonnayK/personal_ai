"""Agent tools (``POST /tools/*``) plus the system operations that share their rules.

Tool rights come from the caller's profile (``data/tool-profiles.json``, a copy of the normative
``config/tool-profiles.json``) and from ``ZonePolicy``; the caller identity is fixed by the
transport (token pinning, canvas headers), never by the model.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .agents import Agent, Snapshot, split_frontmatter
from .audit import AuditLog
from .policy import (
    BARE_NAME_MIN,
    MAX_GRANT_PATHS,
    MAX_READ_CHARS,
    Actor,
    Decision,
    Grant,
    GrantStore,
    Vault,
    VaultError,
    ZonePolicy,
    check_job,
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
CONFIRM_TTL = timedelta(minutes=10)
_AFFIRM = re.compile(
    r"^\W*(?:ok(?:ay)?\W*$"
    r"|(?:ok(?:ay)?[\s,]+)?(?:yes|yeah|yep|sure|do it|go ahead|confirm|please do)\b)",
    re.IGNORECASE,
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
    issued: datetime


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


def _agent_lines(text: str) -> frozenset[str]:
    """Normalised ``agent:`` lines of the frontmatter block (empty without frontmatter)."""
    if not text.startswith("---"):
        return frozenset()
    end = text.find("\n---", 3)
    block = text[3:] if end < 0 else text[3:end]
    found = re.findall(r"^[ \t]*[\"']?agent[\"']?[ \t]*:.*$", block, re.IGNORECASE | re.MULTILINE)
    return frozenset(re.sub(r"\s+", " ", ln).strip() for ln in found)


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
        audit: AuditLog,
        data_dir: Path,
    ) -> None:
        self.vault = vault
        self.policy = policy
        self.grants = grants
        self.turns = turns
        self.search = search
        self._snapshot = snapshot
        self._clock = clock
        self.audit = audit
        self.data_dir = data_dir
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
                ctx.actor,
                rel,
                mode,
                grant=self.grants.get(ctx.grant_id),
                job=ctx.job,
                session=ctx.session,
            )
            if decision.action == "confirm":
                if not ctx.session:
                    raise VaultError("invalid_request", "X-Session is required for confirmations.")
                self.purge_confirms()
                for old, c in list(self._confirms.items()):  # a new token retires the older ones
                    if c.session == ctx.session and c.agent == ctx.actor.name:
                        del self._confirms[old]
                token = secrets.token_urlsafe(9)
                self._confirms[token] = _Confirmation(
                    ctx.actor.name,
                    ctx.session,
                    decision.path,
                    text,
                    mode,
                    self.turns.last_seq(ctx.session),
                    self._clock(),
                )
                snippet = one_line(text)
                if len(snippet) > 80:
                    snippet = snippet[:80] + "…"
                verb = "Replace" if mode == "replace" else "Append"
                return {
                    "status": "needs_confirmation",
                    "path": decision.path,
                    "token": token,
                    "expires_in_turns": CONFIRM_MAX_TURNS,
                    "confirm_prompt": f"{verb} {len(text)} chars to {decision.path}: {snippet}?",
                }
            return self._apply(ctx, decision, text)

    def confirm_write(self, ctx: CallCtx, token: str = "") -> dict[str, object]:
        self._ensure(ctx, "confirm_write")
        with self._lock:
            if not token:  # the token does not survive between chat turns: use this session's one
                token = next(
                    (
                        t
                        for t, c in self._confirms.items()
                        if c.session == (ctx.session or "") and c.agent == ctx.actor.name
                    ),
                    "",
                )
            conf = self._confirms.get(token)
            if conf is None or conf.session != (ctx.session or "") or conf.agent != ctx.actor.name:
                raise VaultError("not_found", "Unknown confirmation token.")
            since = self.turns.user_turns_since(conf.session, conf.seq)
            if conf.issued + CONFIRM_TTL <= self._clock() or len(since) > CONFIRM_MAX_TURNS:
                del self._confirms[token]
                raise VaultError("confirmation_invalid", "The confirmation expired.")
            if not since:
                raise VaultError(
                    "confirmation_invalid", "Ask the owner and wait for a yes in a new turn."
                )
            if not is_affirmative(since[0].text):  # only the first answer counts
                del self._confirms[token]
                raise VaultError(
                    "confirmation_invalid",
                    "The owner's first answer was not a yes; ask again with a new write_note.",
                )
            decision = self.policy.decide(
                ctx.actor,
                conf.path,
                conf.mode,
                confirmed=True,
                job=ctx.job,
                session=ctx.session,
            )
            result = self._apply(ctx, decision, conf.text)
            del self._confirms[token]
            return result

    def purge_confirms(self) -> int:
        """Drop expired confirmation tokens; returns how many."""
        now = self._clock()
        with self._lock:
            dead = [k for k, c in self._confirms.items() if c.issued + CONFIRM_TTL <= now]
            for k in dead:
                del self._confirms[k]
        return len(dead)

    def _apply(self, ctx: CallCtx, decision: Decision, text: str) -> dict[str, object]:
        if decision.via.startswith("grant:"):
            self._guard_agent_frontmatter(decision, text)
        if decision.action == "create":
            body = self._with_frontmatter(ctx, decision.path, text)
            path = self.vault.create(decision.path, body)
            result: dict[str, object] = {"status": "created", "path": path}
        elif decision.action == "replace":
            self._backup(decision.path)
            result = {"status": "replaced", "path": self.vault.replace(decision.path, text)}
            body = text
        else:
            result = {"status": "appended", "path": self.vault.append(decision.path, text)}
            body = text
        self.audit.record(
            agent=ctx.actor.name,
            job=ctx.job,
            session=ctx.session,
            path=decision.path,
            mode=decision.action,
            size=len(body.encode()),
            decision=decision.via,
        )
        return result

    def _guard_agent_frontmatter(self, decision: Decision, text: str) -> None:
        """A grant edits content; it must not hand the agent lasting rights via ``agent:``."""
        old = self.vault.read_if_exists(decision.path)
        new = text
        if decision.action == "append":
            new = old + ("" if not old or old.endswith("\n") else "\n") + text
        if _agent_lines(new) - _agent_lines(old):
            raise VaultError(
                "write_forbidden", "A granted edit may not add or change 'agent:' frontmatter."
            )

    def _backup(self, rel: str) -> None:
        """Copy the note to ``<data>/backups/<ts>-<path-slug>.md`` before it is replaced."""
        src = self.vault.abspath(rel)
        if not src.is_file():
            return
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", rel.removesuffix(".md")).strip("-")
        stem = f"{self._clock():%Y%m%dT%H%M%S}-{slug}"
        dest_dir = self.data_dir / "backups"
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest, n = dest_dir / f"{stem}.md", 2
            while dest.exists():
                dest, n = dest_dir / f"{stem}-{n}.md", n + 1
            shutil.copyfile(src, dest)
        except OSError as exc:
            raise VaultError(
                "internal", "Could not back up the note; nothing was written."
            ) from exc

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
            path = self.vault.append(rel, line)
            self._audit_own(ctx, path, "append", line)
            return {"path": path}

    def _audit_own(self, ctx: CallCtx, path: str, mode: str, text: str) -> None:
        self.audit.record(
            agent=ctx.actor.name,
            job=ctx.job,
            session=ctx.session,
            path=path,
            mode=mode,
            size=len(text.encode()),
            decision="own",
        )

    def _audit_system(self, agent: str, path: str, mode: str, text: str, job: str | None) -> None:
        self.audit.record(
            agent=agent,
            job=job,
            session=None,
            path=path,
            mode=mode,
            size=len(text.encode()),
            decision="system",
        )

    # -- system operations ---------------------------------------------------------------

    def append_journal(
        self, name: str, text: str, job: str | None = None, path: str | None = None
    ) -> dict[str, object]:
        agent = self._agent(name)
        check_job(job)
        if path:
            path = self.vault.normalize(path)
        now = self._clock()
        line = f"- {now:%H:%M} · {one_line(text)}"
        if path:
            line += f" [[{path}]]"
        if job:
            line += f" (job {job})"
        with self._lock:
            rel = f"machine/agents/{agent.name}/journal/{now:%Y-%m-%d}.md"
            written = self.vault.append_or_create(rel, line)
            self._audit_system(agent.name, written, "append", line, job)
            return {"path": written}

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
        check_job(job)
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
            body = "\n".join(fm) + "\n" + text
            written = self.vault.create(rel, body)
            self._audit_system(ag.name, written, "create", body, job)
            return {"path": written}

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
        counts: dict[str, int] = {}
        for note in self.vault.iter_notes("personal"):
            counts[note.name.casefold()] = counts.get(note.name.casefold(), 0) + 1
        for p in paths:
            try:
                norm = self.vault.rel_of(self.vault.abspath(p))
                self.vault.normalize(norm)
            except VaultError:
                bad.append(p)
                continue
            name = norm.rsplit("/", 1)[-1]
            bare_ok = (
                counts.get(name.casefold(), 0) == 1
                and len(name.removesuffix(".md")) >= BARE_NAME_MIN
            )
            if (
                norm.startswith("personal/")
                and self.vault.is_file(norm)
                and is_named(norm, turn.text, bare_ok=bare_ok)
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
            self._audit_system(agent.name, path, "replace", text, None)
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
            path = self.vault.replace("machine/shared/user.md", text)
            self._audit_system("consolidate", path, "replace", text, None)
            return {"path": path, "chars": len(text)}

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
