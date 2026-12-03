"""Browser-facing hardening for the Pipecat runner app (Origin, Host, basic auth, one session).

``/internal/*`` is called by n8n over the Docker network with ``X-Job-Token`` instead: it skips
the Origin and basic-auth checks and is the only path that accepts the ``voice-agent`` Host.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
from collections.abc import Sequence

from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from voice_agent.jobs import VoiceState

INTERNAL_HOST = "voice-agent"
OPEN_PATHS = ("/health",)


def _is_internal(path: str) -> bool:
    return path.startswith("/internal/")


class HostMiddleware:
    """``TrustedHostMiddleware`` with a wider list for ``/internal/*`` only."""

    def __init__(self, app: ASGIApp, hosts: Sequence[str]) -> None:
        self._public = TrustedHostMiddleware(app, allowed_hosts=list(hosts))
        self._internal = TrustedHostMiddleware(app, allowed_hosts=[*hosts, INTERNAL_HOST])

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and _is_internal(scope["path"]):
            await self._internal(scope, receive, send)
        else:
            await self._public(scope, receive, send)


class OriginMiddleware:
    """Refuse browser requests whose Origin is not allowed (CORS alone only hides responses)."""

    def __init__(self, app: ASGIApp, origins: Sequence[str]) -> None:
        self.app = app
        self._origins = {o.lower() for o in origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and not _is_internal(scope["path"]):
            origin = dict(scope["headers"]).get(b"origin")
            if origin is not None and origin.decode("latin-1").lower() not in self._origins:
                if scope["type"] == "http":
                    await PlainTextResponse("Origin not allowed", status_code=403)(
                        scope, receive, send
                    )
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)


class BasicAuthMiddleware:
    """HTTP basic auth on everything except ``/internal/*`` and ``/health``."""

    def __init__(self, app: ASGIApp, user: str, password: str) -> None:
        self.app = app
        self._user = user.encode()
        self._password = password.encode()

    def _ok(self, header: bytes | None) -> bool:
        if header is None:
            return False
        scheme, _, value = header.decode("latin-1").partition(" ")
        if scheme.lower() != "basic":
            return False
        try:
            user, _, password = base64.b64decode(value.strip(), validate=True).partition(b":")
        except (binascii.Error, ValueError):
            return False
        # both compares always run, so timing does not reveal which half was wrong
        good_user = hmac.compare_digest(user, self._user)
        good_password = hmac.compare_digest(password, self._password)
        return good_user and good_password

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] not in ("http", "websocket")
            or _is_internal(path)
            or path in OPEN_PATHS
            or scope.get("method") == "OPTIONS"  # CORS preflight carries no credentials
            or self._ok(dict(scope["headers"]).get(b"authorization"))
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse(
            "Authentication required",
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="voice-agent"'},
        )
        await response(scope, receive, send)


class SingleSessionMiddleware:
    """``POST /start`` or a new WebRTC offer while a voice session is live: the newcomer
    supersedes it (a page reload), except within a short guard of the session starting (409)."""

    def __init__(self, app: ASGIApp, state: VoiceState) -> None:
        self.app = app
        self._state = state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path == "/start":
            if not await self._state.take_over():
                await _busy(scope, receive, send)
                return
        elif path.endswith("api/offer"):
            body = await _read_body(receive)
            receive = _replay(body, receive)
            if _is_new_offer(body) and not await self._state.reserve():
                await _busy(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _is_new_offer(body: bytes) -> bool:
    """An offer with a ``pc_id`` renegotiates the live connection; anything else is new."""
    try:
        data = json.loads(body)
    except ValueError:
        return True
    return not (isinstance(data, dict) and data.get("pc_id"))


async def _busy(scope: Scope, receive: Receive, send: Send) -> None:
    response = JSONResponse({"error": {"code": "session_active"}}, status_code=409)
    await response(scope, receive, send)


async def _read_body(receive: Receive) -> bytes:
    chunks: list[bytes] = []
    more = True
    while more:
        message = await receive()
        chunks.append(message.get("body", b""))
        more = message.get("more_body", False)
    return b"".join(chunks)


def _replay(body: bytes, receive: Receive) -> Receive:
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay


def install_security(
    app: Starlette,
    *,
    state: VoiceState,
    hosts: Sequence[str],
    origins: Sequence[str],
    auth_user: str = "",
    auth_password: str = "",
) -> None:
    """Add the middleware (each ``add_middleware`` wraps the previous ones, so Host runs first)."""
    app.add_middleware(SingleSessionMiddleware, state=state)
    if auth_user and auth_password:
        app.add_middleware(BasicAuthMiddleware, user=auth_user, password=auth_password)
    app.add_middleware(OriginMiddleware, origins=origins)
    app.add_middleware(HostMiddleware, hosts=hosts)
