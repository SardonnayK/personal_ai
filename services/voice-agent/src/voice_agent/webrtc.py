"""Glue that adapts Pipecat's development runner to this deployment.

Three gaps in the runner (pipecat-ai 1.17.0) are closed here:

1. The prebuilt client posts ``enableDefaultIceServers: true`` to ``/start``; with no
   runner ICE servers the runner then answers with ``stun.l.google.com``. We force the
   flag off, so ``iceConfig`` is only ever what ICE_SERVERS says (nothing when empty).
2. ``SmallWebRTCConnection`` never sets aiortc's ``iceTransportPolicy``; we inject it so
   ICE_TRANSPORT_POLICY=relay really gathers TURN relay candidates only.
3. The runner has no health route; we add ``GET /health``.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from aiortc import RTCConfiguration, RTCIceTransportPolicy
from pipecat.runner import run as runner
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from voice_agent.config import IceServer


class NoDefaultStunMiddleware:
    """Rewrite ``POST /start`` bodies so the runner never falls back to Google STUN."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/start":
            await self.app(scope, receive, send)
            return
        chunks: list[bytes] = []
        more = True
        while more:
            message = await receive()
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)
        try:
            data = json.loads(body)
            if isinstance(data, dict):
                data["enableDefaultIceServers"] = False
                body = json.dumps(data).encode()
        except ValueError:
            pass  # not JSON: the runner treats it as an empty request anyway
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        headers = [(k, v) for k, v in scope["headers"] if k != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        await self.app({**scope, "headers": headers}, replay, send)


def apply_ice_transport_policy(policy: str) -> None:
    """Make every SmallWebRTC peer connection use ``policy`` ("all" or "relay")."""
    from pipecat.transports.smallwebrtc import connection

    value = RTCIceTransportPolicy(policy)

    def configuration(**kwargs: Any) -> RTCConfiguration:
        return RTCConfiguration(iceTransportPolicy=value, **kwargs)

    connection.RTCConfiguration = configuration  # type: ignore[assignment]


def export_ice_servers(servers: list[IceServer]) -> None:
    """Hand ICE servers to the runner (it reads PIPECAT_ICE_SERVERS at startup)."""
    if servers:
        os.environ["PIPECAT_ICE_SERVERS"] = json.dumps([s.to_runner_dict() for s in servers])
    else:
        os.environ.pop("PIPECAT_ICE_SERVERS", None)


def install_routes_and_middleware(on_startup: Callable[[], None]) -> None:
    app = runner.app

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(NoDefaultStunMiddleware)

    # Runs after main() has installed the runner's own log sink (lifespans nest, so the
    # runner's later additions wrap this one).
    existing = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(_app: Any) -> AsyncIterator[None]:
        on_startup()
        async with existing(_app):
            yield

    app.router.lifespan_context = lifespan
