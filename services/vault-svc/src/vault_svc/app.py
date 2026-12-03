"""FastAPI app: the vault-svc HTTP API (docs/contracts/vault-svc.openapi.yaml).

Endpoints are plain ``def`` so FastAPI runs them in its threadpool; all vault I/O is blocking
file or SQLite access and must stay off the event loop.
"""

import asyncio
import contextlib
import hmac
import logging
import os
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .agents import Agent, AgentRegistry, Snapshot
from .audit import AuditLog
from .pending import NewResult, PendingStore
from .policy import Actor, GrantStore, Vault, VaultError, ZonePolicy, check_job
from .prompts import PromptAssembler
from .schedules import due_schedules
from .search import SearchService
from .tools import CallCtx, Tools
from .turns import TurnLog

logger = logging.getLogger(__name__)

Head = Literal["voice", "chat", "telegram"]
MAX_BODY_BYTES = 64 * 1024
MIN_TOKEN_CHARS = 32
SWEEP_SECONDS = 60
MAX_HEADER_CHARS = 128
# Ids (agent, session, turn, job, grant, token) are capped at 128 characters.
Id = Annotated[str, Field(max_length=128)]
_MARKERS = re.compile(r"\[\s*(?:delivered\s*:|system\s+note)[^\]]*\]?", re.IGNORECASE)


def strip_markers(text: str) -> str:
    """Remove ``[delivered:...]`` and ``[System note...]`` look-alikes (prompt-frame spoofing)."""
    while (out := _MARKERS.sub("", text)) != text:
        text = out
    return text.strip()


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Refuse request bodies over ``limit`` bytes with 413 (declared or streamed)."""

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.limit:
            await self._reject(scope, receive, send)
            return
        seen = 0
        rejected = False

        async def counting() -> Message:
            nonlocal seen, rejected
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.limit:
                    # answer now: the framework would turn the exception into a 400
                    rejected = True
                    await self._reject(scope, receive, send)
                    raise _BodyTooLarge
            return msg

        async def guarded(msg: Message) -> None:
            if not rejected:
                await send(msg)

        with contextlib.suppress(_BodyTooLarge):
            await self.app(scope, counting, guarded)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        body = {"error": {"code": "invalid_request", "message": "Request body too large."}}
        await JSONResponse(body, status_code=413)(scope, receive, send)


@dataclass(frozen=True)
class Settings:
    vault_path: Path
    data_dir: Path
    tz: str = "UTC"
    search_backend: str = "keyword"
    token_n8n: str | None = None
    token_voice: str | None = None
    token_consolidate: str | None = None
    host: str = "0.0.0.0"  # noqa: S104 - internal Docker network only
    port: int = 8080

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        e = dict(os.environ if env is None else env)
        return cls(
            vault_path=Path(e.get("VAULT_PATH", "/vault")),
            data_dir=Path(e.get("VAULT_SVC_DATA", "/data")),
            tz=e.get("TZ") or "UTC",
            search_backend=e.get("SEARCH_BACKEND", "keyword"),
            token_n8n=e.get("VAULT_SVC_TOKEN_N8N") or None,
            token_voice=e.get("VAULT_SVC_TOKEN_VOICE") or None,
            token_consolidate=e.get("VAULT_SVC_TOKEN_CONSOLIDATE") or None,
            host=e.get("VAULT_SVC_HOST", "0.0.0.0"),  # noqa: S104
            port=int(e.get("VAULT_SVC_PORT", "8080")),
        )

    def validate(self) -> None:
        """Refuse weak or shared tokens (raises ``ValueError``)."""
        configured = {
            "VAULT_SVC_TOKEN_N8N": self.token_n8n,
            "VAULT_SVC_TOKEN_VOICE": self.token_voice,
            "VAULT_SVC_TOKEN_CONSOLIDATE": self.token_consolidate,
        }
        seen: dict[str, str] = {}
        for name, token in configured.items():
            if not token:
                continue
            if len(token) < MIN_TOKEN_CHARS:
                raise ValueError(f"{name} must be at least {MIN_TOKEN_CHARS} characters.")
            if token in seen:
                raise ValueError(f"{name} equals {seen[token]}; tokens must be distinct.")
            seen[token] = name

    def tokens(self) -> list[tuple[str, "Principal"]]:
        out: list[tuple[str, Principal]] = []
        if self.token_n8n:
            out.append((self.token_n8n, Principal("n8n", frozenset({"agent", "system"}))))
        if self.token_voice:
            out.append((self.token_voice, Principal("voice", frozenset({"agent"}), pinned=True)))
        if self.token_consolidate:
            out.append((self.token_consolidate, Principal("consolidate", frozenset({"memory"}))))
        return out


@dataclass(frozen=True)
class Principal:
    name: str
    scopes: frozenset[str]
    pinned: bool = False  # caller identity pinned to the orchestrator


# -- request bodies ------------------------------------------------------------------------


class TurnIn(BaseModel):
    agent: Id
    head: Literal["voice", "chat", "telegram", "job"]
    session: Id
    role: Literal["user", "assistant", "job"]
    text: str = Field(max_length=4000)
    turn_id: Id | None = None
    job: Id | None = None
    path: str | None = None


class SearchIn(BaseModel):
    query: str = Field(max_length=500)
    area: Literal["", "personal", "project", "machine"] = ""


class PathIn(BaseModel):
    path: str


class FolderIn(BaseModel):
    folder: str = ""


class WriteIn(BaseModel):
    path: str
    text: str = Field(max_length=20_000)
    mode: Literal["append", "replace"] = "append"


class TokenIn(BaseModel):
    token: Id = ""


class TextIn(BaseModel):
    text: str = Field(max_length=1000)


class JournalIn(BaseModel):
    text: str = Field(max_length=1000)
    job: Id | None = None
    path: str | None = None


class MemoryIn(BaseModel):
    text: str = Field(max_length=20_000)
    through: date


class ReportIn(BaseModel):
    agent: Id
    agent_version: int | None = None
    job: Id
    source: Literal["voice", "chat", "telegram", "schedule"]
    title: str = Field(max_length=60)
    text: str = Field(max_length=20_000)


class GrantIn(BaseModel):
    agent: Id
    job_id: Id
    session_id: Id
    turn_id: Id
    paths: list[str] = Field(min_length=1, max_length=5)


class PendingIn(BaseModel):
    job_id: str = Field(min_length=1, max_length=64)
    agent: Id
    version: int | None = None
    task: str = Field(max_length=2000)
    status: Literal["done", "error"]
    summary: str = Field(default="", max_length=1000)
    path: str | None = None
    caller: Literal["voice", "chat", "telegram", "schedule"]
    session_id: Id


class DeliveredIn(BaseModel):
    head: Head
    session: Id | None = None


# -- app -----------------------------------------------------------------------------------


@dataclass
class Services:
    settings: Settings
    vault: Vault
    registry: AgentRegistry
    turns: TurnLog
    pending: PendingStore
    search: SearchService
    tools: Tools
    prompts: PromptAssembler
    grants: GrantStore
    audit: AuditLog
    tz: ZoneInfo


def build_services(settings: Settings, clock: Callable[[], datetime] | None = None) -> Services:
    tz = ZoneInfo(settings.tz)
    now = clock or (lambda: datetime.now(tz))
    vault = Vault(settings.vault_path)
    registry = AgentRegistry(vault.root / "machine" / "agents")
    audit = AuditLog(settings.data_dir / "audit.log", now)
    turns = TurnLog(vault, now, audit)
    pending = PendingStore(settings.data_dir / "pending.sqlite3", now)
    search = SearchService(vault, settings.search_backend)
    grants = GrantStore(now)
    tools = Tools(
        vault,
        ZonePolicy(vault),
        grants,
        turns,
        search,
        registry.snapshot,
        now,
        audit,
        settings.data_dir,
    )
    prompts = PromptAssembler(vault, turns, pending, now)
    return Services(
        settings, vault, registry, turns, pending, search, tools, prompts, grants, audit, tz
    )


def create_app(settings: Settings, clock: Callable[[], datetime] | None = None) -> FastAPI:
    settings.validate()
    svc = build_services(settings, clock)
    token_table = settings.tokens()

    def sweep() -> None:
        svc.grants.purge()
        svc.tools.purge_confirms()

    async def sweeper() -> None:
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            try:
                sweep()
            except Exception:
                logger.exception("sweep failed; will retry")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(sweeper())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        svc.pending.close()

    app = FastAPI(
        title="vault-svc",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(BodyLimitMiddleware)
    app.state.svc = svc
    app.state.sweep = sweep

    # -- errors ----------------------------------------------------------------------------

    @app.exception_handler(VaultError)
    def _vault_error(_: Request, exc: VaultError) -> JSONResponse:
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        errs = [{"loc": [str(p) for p in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        body = {
            "error": {
                "code": "invalid_request",
                "message": "Invalid request.",
                "details": {"errors": errs},
            }
        }
        return JSONResponse(body, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "invalid_request"
        return JSONResponse(
            {"error": {"code": code, "message": str(exc.detail)}}, status_code=exc.status_code
        )

    @app.exception_handler(Exception)
    def _internal(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return JSONResponse(
            {"error": {"code": "internal", "message": "Internal error."}}, status_code=500
        )

    # -- auth ------------------------------------------------------------------------------

    def authenticate(authorization: Annotated[str | None, Header()] = None) -> Principal:
        scheme, _, presented = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not presented:
            raise VaultError("unauthorized", "Missing bearer token.")
        match: Principal | None = None
        for token, principal in token_table:  # compare all: constant-time per token
            if hmac.compare_digest(presented.encode(), token.encode()):
                match = principal
        if match is None:
            raise VaultError("unauthorized", "Bad bearer token.")
        return match

    def need(*scopes: str) -> Callable[..., Principal]:
        def dep(principal: Annotated[Principal, Depends(authenticate)]) -> Principal:
            if not principal.scopes.intersection(scopes):
                raise VaultError(
                    "forbidden_scope", f"This token lacks the scope: {' or '.join(scopes)}."
                )
            return principal

        return dep

    agent_scope = Depends(need("agent"))
    system_scope = Depends(need("system"))
    agent_or_system = Depends(need("agent", "system"))
    memory_scope = Depends(need("memory"))

    def call_ctx(
        principal: Annotated[Principal, agent_scope],
        x_caller_agent: Annotated[str | None, Header()] = None,
        x_session: Annotated[str | None, Header()] = None,
        x_job: Annotated[str | None, Header()] = None,
        x_source: Annotated[str | None, Header()] = None,
        x_grant: Annotated[str | None, Header()] = None,
    ) -> CallCtx:
        for value in (x_caller_agent, x_session, x_job, x_source, x_grant):
            if value is not None and len(value) > MAX_HEADER_CHARS:
                raise VaultError("invalid_request", "A header value is too long.")
        check_job(x_job)
        snap = svc.registry.snapshot()
        if principal.pinned:
            agent = snap.orchestrator
            if agent is None:
                raise _orchestrator_invalid(snap)
            if x_caller_agent and x_caller_agent.strip().casefold() != agent.name:
                raise VaultError("forbidden_scope", f"This token acts only as '{agent.name}'.")
        else:
            if not x_caller_agent:
                raise VaultError("invalid_request", "X-Caller-Agent is required.")
            agent = _find(snap, x_caller_agent)
            if not agent.meta.enabled:
                raise VaultError("agent_disabled", f"Agent '{agent.name}' is disabled.")
        actor = Actor(agent.name, agent.meta.role, agent.meta.tool_profile)
        return CallCtx(
            actor, x_session, x_job, x_source, x_grant, system="system" in principal.scopes
        )

    ctx_dep = Depends(call_ctx)

    # -- helpers ---------------------------------------------------------------------------

    def _orchestrator_invalid(snap: Snapshot) -> VaultError:
        return VaultError(
            "agent_invalid",
            "Orchestrator definition invalid, run agents.sh validate.",
            {"errors": snap.errors},
        )

    def _find(snap: Snapshot, name: str) -> Agent:
        agent = snap.resolve(name)
        if agent is not None:
            return agent
        key = name.strip().casefold()
        if key == "orchestrator":
            raise _orchestrator_invalid(snap)
        if key in {r.dirname.casefold() for r in snap.results if r.errors}:
            raise VaultError("agent_invalid", f"Agent '{name}' failed validation.")
        raise VaultError(
            "agent_not_found",
            f"No agent named '{name}'.",
            {"roster": [a.name for a in snap.roster()]},
        )

    # -- system ----------------------------------------------------------------------------

    @app.get("/health")
    def health() -> JSONResponse:
        snap = svc.registry.snapshot()
        body: dict[str, object] = {
            "status": "ok" if snap.orchestrator and not snap.invalid else "degraded",
            "search_backend": svc.search.serving,
            "invalid_agents": snap.invalid,
        }
        if snap.orchestrator:
            body["orchestrator"] = f"{snap.orchestrator.name}@{snap.orchestrator.meta.version}"
        return JSONResponse(body, status_code=200 if svc.vault.root.is_dir() else 503)

    # -- agents ----------------------------------------------------------------------------

    @app.get("/agents")
    def list_agents(_: Annotated[Principal, agent_scope]) -> dict[str, object]:
        snap = svc.registry.snapshot()
        agents = ([snap.orchestrator] if snap.orchestrator else []) + snap.roster()
        return {
            "agents": [
                {
                    "name": a.name,
                    "version": a.meta.version,
                    "display_name": a.meta.display_name,
                    "role": a.meta.role,
                    "description": a.meta.description,
                    "model_hint": a.meta.model_hint,
                    "tool_profile": a.meta.tool_profile,
                }
                for a in agents
            ]
        }

    @app.get("/agents/{name}/prompt")
    def agent_prompt(
        _: Annotated[Principal, agent_scope],
        name: str,
        instance: Literal["voice", "text", "subagent"],
        head: Head | None = None,
        session: str | None = None,
        model: Literal["local", "cloud"] = "local",
    ) -> dict[str, object]:
        snap = svc.registry.snapshot()
        agent = _find(snap, name)
        if instance == "subagent" and agent.meta.role != "subagent":
            raise VaultError("not_subagent", f"'{agent.name}' is the orchestrator.")
        if instance != "subagent" and agent.meta.role != "orchestrator":
            raise VaultError("invalid_request", "voice and text instances need the orchestrator.")
        assembled = svc.prompts.assemble(snap, agent, instance, model)
        m = agent.meta
        return {
            "name": m.name,
            "version": m.version,
            "role": m.role,
            "enabled": m.enabled,
            "system_message": assembled.system_message,
            "pending_ids": assembled.pending_ids,
            "model_hint": m.model_hint,
            "tool_profile": m.tool_profile,
            "max_iterations": m.max_iterations,
            "tts_voice": m.tts_voice,
            "greeting": m.greeting,
        }

    @app.get("/agents/{name}/consolidation-input")
    def consolidation_input(_: Annotated[Principal, memory_scope], name: str) -> dict[str, object]:
        return svc.tools.consolidation_input(_find(svc.registry.snapshot(), name).name)

    @app.put("/agents/{name}/memory")
    def put_memory(
        _: Annotated[Principal, memory_scope], name: str, body: MemoryIn
    ) -> dict[str, object]:
        agent = _find(svc.registry.snapshot(), name)
        return svc.tools.put_memory(agent.name, body.text, body.through)

    @app.post("/agents/{name}/journal")
    def append_journal(
        _: Annotated[Principal, system_scope], name: str, body: JournalIn
    ) -> dict[str, object]:
        agent = _find(svc.registry.snapshot(), name)
        return svc.tools.append_journal(agent.name, body.text, body.job, body.path)

    @app.put("/shared/user")
    def put_user(_: Annotated[Principal, memory_scope], body: MemoryIn) -> dict[str, object]:
        return svc.tools.put_user(body.text)

    @app.get("/schedules/due")
    def schedules_due(
        _: Annotated[Principal, system_scope],
        frm: Annotated[datetime, Query(alias="from")],
        to: datetime,
    ) -> list[dict[str, str]]:
        due = due_schedules(svc.registry.snapshot(), frm, to, svc.tz)
        return [{"agent": d.agent, "id": d.id, "task": d.task} for d in due]

    # -- logs ------------------------------------------------------------------------------

    @app.post("/turns")
    def post_turn(principal: Annotated[Principal, agent_or_system], body: TurnIn) -> dict[str, str]:
        if principal.name == "voice" and (
            body.head != "voice" or not body.session.startswith("voice:")
        ):
            raise VaultError(
                "forbidden_scope", "The voice token may log only head 'voice' in 'voice:' sessions."
            )
        snap = svc.registry.snapshot()
        if snap.orchestrator is None or body.agent.strip().casefold() != snap.orchestrator.name:
            raise VaultError("invalid_request", "The conversation log belongs to the orchestrator.")
        turn_id = svc.turns.append(
            snap.orchestrator.name,
            body.head,
            body.role,
            body.text,
            body.session,
            body.turn_id,
            body.job,
            body.path,
        )
        return {"turn_id": turn_id}

    @app.post("/reports")
    def post_report(_: Annotated[Principal, system_scope], body: ReportIn) -> dict[str, object]:
        agent = _find(svc.registry.snapshot(), body.agent)
        return svc.tools.write_report(
            agent.name, body.job, body.source, body.title, body.text, body.agent_version
        )

    # -- tools -----------------------------------------------------------------------------

    @app.post("/tools/search_notes")
    def tool_search(ctx: Annotated[CallCtx, ctx_dep], body: SearchIn) -> dict[str, object]:
        return svc.tools.search_notes(ctx, body.query, body.area)

    @app.post("/tools/read_note")
    def tool_read(ctx: Annotated[CallCtx, ctx_dep], body: PathIn) -> dict[str, object]:
        return svc.tools.read_note(ctx, body.path)

    @app.post("/tools/list_notes")
    def tool_list(ctx: Annotated[CallCtx, ctx_dep], body: FolderIn) -> dict[str, object]:
        return svc.tools.list_notes(ctx, body.folder)

    @app.post("/tools/write_note")
    def tool_write(ctx: Annotated[CallCtx, ctx_dep], body: WriteIn) -> dict[str, object]:
        return svc.tools.write_note(ctx, body.path, body.text, body.mode)

    @app.post("/tools/confirm_write")
    def tool_confirm(ctx: Annotated[CallCtx, ctx_dep], body: TokenIn) -> dict[str, object]:
        return svc.tools.confirm_write(ctx, body.token)

    @app.post("/tools/log_today")
    def tool_log(ctx: Annotated[CallCtx, ctx_dep], body: TextIn) -> dict[str, object]:
        return svc.tools.log_today(ctx, body.text)

    # -- grants ----------------------------------------------------------------------------

    @app.post("/grants", status_code=201)
    def create_grant(_: Annotated[Principal, system_scope], body: GrantIn) -> dict[str, object]:
        agent = _find(svc.registry.snapshot(), body.agent)
        g = svc.tools.create_grant(
            agent.name, body.job_id, body.session_id, body.turn_id, body.paths
        )
        return {
            "grant_id": g.grant_id,
            "agent": g.agent,
            "job_id": g.job_id,
            "turn_id": g.turn_id,
            "paths": list(g.paths),
            "expires_at": g.expires_at.isoformat(),
        }

    @app.delete("/grants/{grant_id}", status_code=204)
    def revoke_grant(_: Annotated[Principal, system_scope], grant_id: str) -> Response:
        svc.grants.revoke(grant_id)
        return Response(status_code=204)

    # -- pending results (D8) --------------------------------------------------------------

    @app.post("/pending")
    def enqueue_pending(_: Annotated[Principal, system_scope], body: PendingIn) -> JSONResponse:
        agent = _find(svc.registry.snapshot(), body.agent)
        check_job(body.job_id)
        path = svc.vault.normalize(body.path) if body.path else None
        row, created = svc.pending.enqueue(
            NewResult(
                job_id=body.job_id,
                agent=agent.name,
                task=strip_markers(body.task),
                status=body.status,
                caller=body.caller,
                session_id=body.session_id,
                summary=strip_markers(body.summary),
                version=body.version or agent.meta.version,
                path=path,
            )
        )
        return JSONResponse(row, status_code=201 if created else 200)

    @app.get("/pending")
    def list_pending(
        _: Annotated[Principal, agent_or_system],
        session: str | None = None,
        head: Literal["voice", "chat", "telegram", "schedule"] | None = None,
        status: Literal["pending", "delivered", "all"] = "pending",
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> dict[str, object]:
        rows = svc.pending.list(session=session, head=head, status=status, limit=limit)
        return {"results": rows}

    @app.get("/pending/block")
    def pending_block(_: Annotated[Principal, agent_scope]) -> dict[str, object]:
        block, ids, count = svc.pending.block()
        return {"block": block, "ids": ids, "count": count}

    @app.post("/pending/{job_id}/delivered")
    def mark_delivered(
        _: Annotated[Principal, agent_or_system], job_id: str, body: DeliveredIn
    ) -> dict[str, object]:
        row = svc.pending.mark_delivered(job_id, body.head, body.session)
        if row is None:
            raise VaultError("not_found", f"No pending result for job '{job_id}'.")
        return row

    return app
