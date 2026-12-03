"""The six orchestrator tools (``config/tool-profiles.json``) as Pipecat direct functions.

Five call vault-svc over HTTP; ``delegate`` posts to the n8n ``run-subagent`` webhook and
answers with a canned "On it." instead of another LLM pass. Errors are returned as
``{"error": ...}`` so the model can tell the owner instead of the call failing.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import httpx
from loguru import logger
from pipecat.frames.frames import FunctionCallResultProperties, TTSSpeakFrame
from pipecat.services.llm_service import FunctionCallParams

from voice_agent.jobs import InflightJobs, TurnLogger
from voice_agent.vaultclient import VaultClient, VaultError

TOOL_NAMES = ("search_notes", "read_note", "write_note", "confirm_write", "log_today", "delegate")
ON_IT = "On it."
COULD_NOT_START = "I couldn't start that job."
SILENT = FunctionCallResultProperties(run_llm=False)
MAX_TOOL_CALLS_PER_TURN = 3
MAX_TASK_CHARS = 2000
MAX_EDIT_PATHS = 5
TOOL_LIMIT_MESSAGE = (
    "Tool call limit for this turn reached. Do not call more tools; answer the owner now "
    "with what you have."
)
DELEGATE_LIMIT_MESSAGE = (
    "Two background jobs are already running. Do not delegate again; tell the owner to wait "
    "for one of them to finish."
)


def build_tools(
    *,
    vault: VaultClient,
    http: httpx.AsyncClient,
    turns: TurnLogger,
    session: str,
    run_subagent_url: str,
    job_token: str,
    callback_base: str,
    inflight: InflightJobs | None = None,
) -> list[Callable[..., Any]]:
    jobs = inflight if inflight is not None else InflightJobs()
    budget = {"turn": object(), "used": 0}  # tool calls spent in the current user turn

    async def _over_budget(params: FunctionCallParams) -> bool:
        """Count this call against the turn's budget; refuse (with an error result) past it."""
        turn = turns.last_user_turn_id
        if budget["turn"] != turn:
            budget["turn"], budget["used"] = turn, 0
        budget["used"] = int(budget["used"]) + 1
        if int(budget["used"]) <= MAX_TOOL_CALLS_PER_TURN:
            return False
        await params.result_callback({"error": TOOL_LIMIT_MESSAGE, "code": "tool_limit"})
        return True

    async def _vault_tool(params: FunctionCallParams, name: str, payload: dict[str, Any]) -> None:
        if await _over_budget(params):
            return
        await turns.flush()  # confirmations and grants are checked against logged turns
        try:
            result = await vault.tool(name, payload, session)
        except VaultError as exc:
            result = {"error": exc.message, "code": exc.code}
        if result.get("status") == "needs_confirmation":
            ask = (
                "Read confirm_prompt to the owner word for word as the question. "
                if result.get("confirm_prompt")
                else "Ask the owner to confirm. "
            )
            result["instruction"] = (
                f"{ask}Only after a clear yes in their next turn, call confirm_write with "
                "this token."
            )
        await params.result_callback(result)

    async def search_notes(params: FunctionCallParams, query: str, area: str = ""):
        """Search the owner's notes. Returns ranked paths with snippets.

        Args:
            query: Word or phrase to look for.
            area: Optional area: personal, project or machine. Empty searches everything.
        """
        await _vault_tool(params, "search_notes", {"query": query, "area": area})

    async def read_note(params: FunctionCallParams, path: str):
        """Read one note by path. Long notes are truncated.

        Args:
            path: Note path relative to the vault, ending in .md.
        """
        await _vault_tool(params, "read_note", {"path": path})

    async def write_note(params: FunctionCallParams, path: str, text: str):
        """Create a note (a bare name goes to the inbox) or append to an existing one.

        Args:
            path: A bare note name, or a path relative to the vault.
            text: Text to write.
        """
        await _vault_tool(params, "write_note", {"path": path, "text": text, "mode": "append"})

    async def confirm_write(params: FunctionCallParams, token: str):
        """Confirm a pending write after the owner said yes in a new turn.

        Args:
            token: The confirmation token returned by write_note.
        """
        await _vault_tool(params, "confirm_write", {"token": token})

    async def log_today(params: FunctionCallParams, text: str):
        """Append one line to today's daily note.

        Args:
            text: The line to log.
        """
        await _vault_tool(params, "log_today", {"text": text})

    async def delegate(
        params: FunctionCallParams, agent: str, task: str, edit_paths: list[str] | None = None
    ):
        """Hand a self-contained task to a subagent (scout reads and researches, scribe writes).

        Args:
            agent: Subagent name, for example scout or scribe.
            task: Complete task that stands alone; the subagent cannot hear this conversation.
            edit_paths: Existing personal notes the owner's request named and that may be edited.
        """
        if await _over_budget(params):
            return
        if jobs.full():
            await params.result_callback({"error": DELEGATE_LIMIT_MESSAGE, "code": "job_limit"})
            return
        job_id = f"j-{uuid.uuid4().hex[:8]}"
        turn_id = turns.last_user_turn_id or uuid.uuid4().hex
        if not job_token:  # never send an empty token
            logger.error("JOB_TOKEN is empty: not calling run-subagent")
        else:
            jobs.add(job_id)  # reserved in the same step as the check: no await in between
        payload = {
            "job_id": job_id,
            "agent": agent,
            "task": task[:MAX_TASK_CHARS],
            "caller": "voice",
            "session_id": session,
            "turn_id": turn_id,
            "edit_paths": (edit_paths or [])[:MAX_EDIT_PATHS],
            "callback_url": f"{callback_base.rstrip('/')}/internal/jobs/{job_id}",
        }
        started = False
        try:
            await turns.flush()  # the grant check needs the owner's turn to exist
            if job_token:
                resp = await http.post(
                    run_subagent_url, json=payload, headers={"X-Job-Token": job_token}
                )
                started = resp.status_code == 202
                if not started:
                    logger.warning(f"run-subagent answered HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            logger.warning(f"run-subagent request failed: {exc!r}")
        finally:
            if not started:
                jobs.finish(job_id)
        # Canned speech, no LLM pass (U9). append_to_context=False keeps the tool-call/result
        # pair adjacent in the context.
        await params.llm.push_frame(
            TTSSpeakFrame(ON_IT if started else COULD_NOT_START, append_to_context=False)
        )
        result: dict[str, Any] = (
            {"status": "started", "job_id": job_id}
            if started
            else {"error": "The job could not be started."}
        )
        await params.result_callback(result, properties=SILENT)

    return [search_notes, read_note, write_note, confirm_write, log_today, delegate]
