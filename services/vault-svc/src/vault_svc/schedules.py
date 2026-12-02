"""Compute due schedules from agent definitions (ADR-041)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .agents import Snapshot
from .policy import VaultError

MAX_WINDOW = timedelta(days=7)


@dataclass(frozen=True)
class Due:
    agent: str
    id: str
    task: str


def _local(dt: datetime, tz: ZoneInfo) -> datetime:
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)


def due_schedules(snapshot: Snapshot, frm: datetime, to: datetime, tz: ZoneInfo) -> list[Due]:
    """Schedules whose local fire time ``t`` satisfies ``frm <= t < to``.

    Naive datetimes are read as local time. Only enabled, valid subagents fire.
    """
    frm, to = _local(frm, tz), _local(to, tz)
    if to < frm:
        raise VaultError("invalid_request", "'from' must not be after 'to'.")
    if to - frm > MAX_WINDOW:
        raise VaultError("invalid_request", "The window may span at most 7 days.")
    out: list[tuple[datetime, Due]] = []
    day = frm.date()
    while day <= to.date():
        for agent in snapshot.roster():
            for sched in agent.meta.schedules or []:
                if day.weekday() not in sched.weekdays():
                    continue
                h, m = sched.hour_minute()
                fire = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
                if frm <= fire < to:
                    out.append((fire, Due(agent.name, sched.id, sched.task)))
        day += timedelta(days=1)
    out.sort(key=lambda item: (item[0], item[1].agent, item[1].id))
    return [d for _, d in out]
