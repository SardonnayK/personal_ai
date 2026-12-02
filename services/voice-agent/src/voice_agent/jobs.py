"""Session-level behaviour: turn logging, the lull detector and the /internal HTTP endpoints."""

from __future__ import annotations

import asyncio
import hmac
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from loguru import logger

from voice_agent.vaultclient import VaultClient, VaultError


class TurnLogger:
    """Fire-and-forget ``POST /turns`` that keeps its order; ``flush`` waits for the backlog."""

    def __init__(self, vault: VaultClient, session: str) -> None:
        self._vault = vault
        self._session = session
        self._tail: asyncio.Task[None] | None = None
        self.last_user_turn_id: str | None = None

    def _chain(self, coro_fn: Callable[[], Awaitable[None]]) -> None:
        prev = self._tail

        async def run() -> None:
            if prev is not None:
                await prev
            try:
                await coro_fn()
            except VaultError as exc:
                logger.warning(f"vault-svc call failed: {exc}")

        self._tail = asyncio.create_task(run())

    def user_turn(self, text: str) -> str:
        turn_id = uuid.uuid4().hex
        self.last_user_turn_id = turn_id
        self._chain(lambda: self._vault.post_turn(self._session, "user", text, turn_id))
        return turn_id

    def assistant_turn(self, text: str) -> None:
        self._chain(lambda: self._vault.post_turn(self._session, "assistant", text))

    def delivered(self, job_id: str) -> None:
        self._chain(lambda: self._vault.mark_delivered(job_id, self._session))

    async def flush(self) -> None:
        if self._tail is not None:
            await asyncio.shield(self._tail)


class LullMonitor:
    """Raises one pending result when the room has been quiet for ``lull_seconds``.

    Quiet means: the bot is not speaking, the user is not speaking, and nothing new happened for
    the whole period (every start/stop event re-arms the timer). Each result is raised at most
    once per session; it stays pending in vault-svc until the model reports it delivered.
    """

    def __init__(
        self,
        lull_seconds: float,
        fetch_oldest: Callable[[set[str]], Awaitable[dict[str, Any] | None]],
        raise_result: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        self._lull = lull_seconds
        self._fetch = fetch_oldest
        self._raise = raise_result
        self._task: asyncio.Task[None] | None = None
        self._user_speaking = False
        self._bot_speaking = False
        self._awaiting_reply = False
        self.raised: set[str] = set()

    @property
    def busy(self) -> bool:
        return self._user_speaking or self._bot_speaking

    def user_started(self) -> None:
        self._user_speaking = True
        self._cancel()

    def user_stopped(self) -> None:
        self._user_speaking = False
        self._awaiting_reply = True
        self.arm()

    def bot_started(self) -> None:
        self._bot_speaking = True
        self._awaiting_reply = False
        self._cancel()

    def bot_stopped(self) -> None:
        self._bot_speaking = False
        self.arm()

    def arm(self) -> None:
        """(Re)start the quiet-period timer; a no-op while someone is speaking."""
        self._cancel()
        if not self.busy:
            self._task = asyncio.create_task(self._wait())

    def close(self) -> None:
        self._cancel()

    def _cancel(self) -> None:
        if self._task is not None and self._task is not asyncio.current_task():
            self._task.cancel()
        self._task = None

    async def _wait(self) -> None:
        await asyncio.sleep(self._lull)
        if self._awaiting_reply:  # the model is still answering: give it one more period
            await asyncio.sleep(self._lull)
        if self.busy:
            return
        try:
            item = await self._fetch(self.raised)
        except VaultError as exc:
            logger.warning(f"lull: could not read pending results: {exc}")
            return
        if item is None or self.busy:
            return
        self.raised.add(item["job_id"])
        self._awaiting_reply = True
        self._task = None  # the next lull needs the bot to speak (and stop) first
        await self._raise(item)


class VoiceState:
    """Is a voice session connected? Also the hook the nudge endpoint calls."""

    def __init__(self) -> None:
        self.session_id: str | None = None
        self.since: datetime | None = None
        self._on_nudge: Callable[[], Awaitable[None]] | None = None

    @property
    def live(self) -> bool:
        return self.session_id is not None

    def connect(self, session_id: str, on_nudge: Callable[[], Awaitable[None]]) -> None:
        self.session_id = session_id
        self.since = datetime.now(UTC)
        self._on_nudge = on_nudge

    def disconnect(self) -> None:
        self.session_id = None
        self.since = None
        self._on_nudge = None

    async def nudge(self) -> None:
        if self._on_nudge is not None:
            await self._on_nudge()

    def status(self) -> dict[str, Any]:
        return {"voice_live": self.live, "since": self.since.isoformat() if self.since else None}


STATE = VoiceState()


def install_internal_routes(app: FastAPI, state: VoiceState, job_token: str) -> None:
    """``POST /internal/jobs/{job_id}`` (nudge, token-protected) and ``GET /internal/status``."""

    @app.post("/internal/jobs/{job_id}", include_in_schema=False)
    async def nudge(
        job_id: str, x_job_token: Annotated[str | None, Header()] = None
    ) -> JSONResponse:
        ok = bool(job_token) and hmac.compare_digest(
            (x_job_token or "").encode(), job_token.encode()
        )
        if not ok:
            return JSONResponse({"error": {"code": "unauthorized"}}, status_code=401)
        logger.info(f"nudge for job {job_id}")
        try:
            await state.nudge()
        except Exception as exc:  # the nudge is best effort; the result is already durable
            logger.warning(f"nudge handling failed: {exc!r}")
        return JSONResponse({}, status_code=202)

    @app.get("/internal/status", include_in_schema=False)
    async def status() -> dict[str, Any]:
        return state.status()
