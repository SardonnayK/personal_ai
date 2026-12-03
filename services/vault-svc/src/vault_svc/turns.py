"""Conversation log (ADR-045) and the in-memory turn index used by confirmations and grants.

The log file is the durable record. The index (turn ids, per-session user turns) lives in memory:
it only has to outlive a confirmation (3 turns) or a grant (30 minutes).
"""

from __future__ import annotations

import re
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .agents import est_tokens
from .audit import AuditLog
from .policy import Vault, VaultError, check_job

LOG_LINE_MAX = 1000
_MAX_INDEX = 1000
_JOB_ID = re.compile(r"\(job ([^)\s]+)\)\s*$")


def one_line(text: str, cap: int = LOG_LINE_MAX) -> str:
    """One physical line: newlines become ' ⏎ ', blanks collapse, capped with an ellipsis."""
    out = re.sub(r"[ \t]+", " ", re.sub(r"\s*[\r\n]+\s*", " ⏎ ", text.strip()))
    return out if len(out) <= cap else out[: cap - 1].rstrip() + "…"


@dataclass(frozen=True)
class TurnRecord:
    turn_id: str
    session: str
    role: str
    text: str
    seq: int


class TurnLog:
    def __init__(
        self, vault: Vault, clock: Callable[[], datetime], audit: AuditLog | None = None
    ) -> None:
        self.vault = vault
        self._clock = clock
        self._audit = audit
        self._lock = threading.Lock()
        self._seq = 0
        self._by_id: OrderedDict[str, TurnRecord] = OrderedDict()
        self._user: dict[str, list[TurnRecord]] = {}

    def append(
        self,
        owner: str,
        head: str,
        role: str,
        text: str,
        session: str,
        turn_id: str | None = None,
        job: str | None = None,
        path: str | None = None,
    ) -> str:
        with self._lock:
            now = self._clock()
            check_job(job)
            if path:
                path = self.vault.normalize(path)
            if turn_id is not None and turn_id in self._by_id:
                raise VaultError("conflict", f"Duplicate turn_id '{turn_id}'.")
            body = one_line(text)
            if role == "job":
                body = (
                    f"job: {body}"
                    + (f" [[{path}]]" if path else "")
                    + (f" (job {job})" if job else "")
                )
            else:
                body = f"{role}: {body}"
            line = f"- {now:%H:%M:%S} · {head} · {body}"
            log_rel = self.vault.append_or_create(
                f"machine/agents/{owner}/log/{now:%Y-%m-%d}.md", line
            )
            if self._audit:
                self._audit.record(
                    agent=owner,
                    job=job,
                    session=session,
                    path=log_rel,
                    mode="append",
                    size=len(line.encode()),
                    decision="system",
                )
            self._seq += 1
            tid = turn_id or str(uuid.uuid4())
            rec = TurnRecord(tid, session, role, text, self._seq)
            self._by_id[tid] = rec
            while len(self._by_id) > _MAX_INDEX:
                self._by_id.popitem(last=False)
            if role == "user":
                hist = self._user.setdefault(session, [])
                hist.append(rec)
                del hist[:-50]
            return tid

    def turn(self, turn_id: str) -> TurnRecord | None:
        return self._by_id.get(turn_id)

    def last_seq(self, session: str) -> int:
        hist = self._user.get(session)
        return hist[-1].seq if hist else 0

    def user_turns_since(self, session: str, seq: int) -> list[TurnRecord]:
        return [t for t in self._user.get(session, []) if t.seq > seq]

    def tail(self, owner: str, max_tokens: int, skip_jobs: set[str] | None = None) -> str:
        """The newest log lines that fit ``max_tokens``, oldest first (yesterday, then today).

        Job lines whose job is still pending are skipped: the pending block carries them.
        """
        now = self._clock()
        skip = skip_jobs or set()
        lines: list[str] = []
        for day in (now - timedelta(days=1), now):
            rel = f"machine/agents/{owner}/log/{day:%Y-%m-%d}.md"
            try:
                text = self.vault.read_if_exists(rel)
            except VaultError:
                continue
            lines.extend(ln for ln in text.splitlines() if ln.startswith("- "))
        kept: list[str] = []
        used = 0
        for ln in reversed(lines):
            m = _JOB_ID.search(ln)
            if m and m.group(1) in skip:
                continue
            used += est_tokens(ln) + 1
            if used > max_tokens:
                break
            kept.append(ln)
        kept.reverse()
        return "\n".join(kept)
