"""Durable pending-results queue (D8).

Storage: SQLite in the vault-svc data dir (``VAULT_SVC_DATA``, a Docker volume). One file gives
atomic, idempotent enqueue and mark-delivered, ordered reads and restart survival with the
stdlib alone, and it keeps mutable delivery state out of the human-readable vault; the vault
still carries the permanent record (daily note, journal, conversation log).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .turns import one_line

BLOCK_MAX_LINES = 3
BLOCK_MAX_CHARS = 440  # ~110 tokens; the "Pending results:" heading brings it to ~120
_LINE_MAX = 140
_TASK_MAX = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pending (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL UNIQUE,
    agent TEXT NOT NULL,
    version INTEGER,
    task TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    path TEXT,
    caller TEXT NOT NULL,
    session_id TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    delivered_head TEXT,
    delivered_session TEXT
)
"""


@dataclass(frozen=True)
class NewResult:
    job_id: str
    agent: str
    task: str
    status: str
    caller: str
    session_id: str
    summary: str = ""
    version: int | None = None
    path: str | None = None


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="microseconds")


def _row(r: sqlite3.Row) -> dict[str, object]:
    d = dict(r)
    d.pop("id")
    return d


class PendingStore:
    def __init__(self, db_path: Path, clock: Callable[[], datetime]) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def enqueue(self, item: NewResult) -> tuple[dict[str, object], bool]:
        """Insert a result. Returns (row, created); a repeat job_id returns the stored row."""
        with self._lock:
            cur = self._db.execute(
                """INSERT OR IGNORE INTO pending
                   (job_id, agent, version, task, status, summary, path, caller, session_id,
                    created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    item.job_id,
                    item.agent,
                    item.version,
                    item.task,
                    item.status,
                    item.summary,
                    item.path,
                    item.caller,
                    item.session_id,
                    _iso(self._clock()),
                ),
            )
            self._db.commit()
            row = self._db.execute(
                "SELECT * FROM pending WHERE job_id=?", (item.job_id,)
            ).fetchone()
        return _row(row), cur.rowcount == 1

    def list(
        self,
        *,
        session: str | None = None,
        head: str | None = None,
        status: str = "pending",
        limit: int = 50,
    ) -> list[dict[str, object]]:
        where, args = [], []
        if status != "all":
            where.append("state=?")
            args.append(status)
        if session:
            where.append("session_id=?")
            args.append(session)
        if head:
            where.append("caller=?")
            args.append(head)
        sql = "SELECT * FROM pending"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id LIMIT ?"
        with self._lock:
            rows = self._db.execute(sql, (*args, limit)).fetchall()
        return [_row(r) for r in rows]

    def mark_delivered(
        self, job_id: str, head: str, session: str | None
    ) -> dict[str, object] | None:
        with self._lock:
            self._db.execute(
                """UPDATE pending SET state='delivered', delivered_at=?, delivered_head=?,
                   delivered_session=? WHERE job_id=? AND state='pending'""",
                (_iso(self._clock()), head, session, job_id),
            )
            self._db.commit()
            row = self._db.execute("SELECT * FROM pending WHERE job_id=?", (job_id,)).fetchone()
        return _row(row) if row else None

    def pending_ids(self) -> set[str]:
        return {str(r["job_id"]) for r in self.list(limit=10_000)}

    def block(self) -> tuple[str, list[str], int]:
        """The compact prompt block: (text, ids shown, total pending). Empty when none."""
        rows = self.list(limit=10_000)
        total = len(rows)
        if not total:
            return "", [], 0
        shown = rows if total <= BLOCK_MAX_LINES else rows[: BLOCK_MAX_LINES - 1]
        lines = [_line(r) for r in shown]
        if total > len(shown):
            lines.append(f"+{total - len(shown)} more pending")
        text = "\n".join(lines)
        if len(text) > BLOCK_MAX_CHARS:
            text = text[: BLOCK_MAX_CHARS - 1].rstrip() + "…"
        return text, [str(r["job_id"]) for r in shown], total


def _clip(text: str, cap: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= cap else text[: max(cap - 1, 0)].rstrip() + "…"


def _line(r: dict[str, object]) -> str:
    prefix = (
        f"- [{r['job_id']}] {one_line(str(r['agent']))}: {_clip(str(r['task']), _TASK_MAX)} -> "
    )
    suffix = f" [[{one_line(str(r['path']))}]]" if r["path"] else ""
    summary = str(r["summary"]) or "finished"
    if r["status"] == "error":
        summary = "FAILED: " + summary
    room = max(_LINE_MAX - len(prefix) - len(suffix), 20)
    return prefix + _clip(summary, room) + suffix
