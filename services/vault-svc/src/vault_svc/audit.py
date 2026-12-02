"""Metadata-only write audit trail: one JSON line per vault write, never the content."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class AuditLog:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self.path = path
        self._clock = clock
        self._lock = threading.Lock()

    def record(
        self,
        *,
        agent: str,
        job: str | None,
        session: str | None,
        path: str,
        mode: str,
        size: int,
        decision: str,
    ) -> None:
        """Append one line. A failing audit write is logged loudly but never undoes the write."""
        entry = {
            "ts": self._clock().isoformat(timespec="seconds"),
            "agent": agent,
            "job": job,
            "session": session,
            "path": path,
            "mode": mode,
            "bytes": size,
            "decision": decision,
        }
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
        except OSError:
            logger.exception("audit log write failed for %s", path)
