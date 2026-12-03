import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pipecat.adapters.llm.schemas.direct_function import DirectFunctionWrapper
from pipecat.frames.frames import TTSSpeakFrame

from voice_agent.jobs import InflightJobs, TurnLogger
from voice_agent.tools import COULD_NOT_START, ON_IT, TOOL_NAMES, build_tools

from .conftest import FakeVault

PROFILES = Path(__file__).parents[3] / "config" / "tool-profiles.json"
N8N_URL = "http://n8n:5678/webhook/run-subagent"


class N8n:
    def __init__(self, status: int = 202) -> None:
        self.status = status
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json={"job_id": "x"})


class Harness:
    def __init__(
        self, vault, n8n: N8n, *, inflight: InflightJobs | None = None, job_token: str = "jt"
    ) -> None:
        self.pushed: list[Any] = []
        self.results: list[tuple[Any, Any]] = []
        self.turns = TurnLogger(vault, "voice:s1")
        http = httpx.AsyncClient(transport=httpx.MockTransport(n8n.handle))
        self.tools = {
            fn.__name__: fn
            for fn in build_tools(
                vault=vault,
                http=http,
                turns=self.turns,
                session="voice:s1",
                run_subagent_url=N8N_URL,
                job_token=job_token,
                callback_base="http://voice-agent:7860",
                inflight=inflight,
            )
        }

        async def push_frame(frame: Any) -> None:
            self.pushed.append(frame)

        async def result_callback(result: Any, properties: Any = None) -> None:
            self.results.append((result, properties))

        self.params = SimpleNamespace(
            llm=SimpleNamespace(push_frame=push_frame), result_callback=result_callback
        )


@pytest.fixture
def n8n() -> N8n:
    return N8n()


@pytest.fixture
def h(vault, n8n: N8n) -> Harness:
    return Harness(vault, n8n)


def test_exactly_the_six_orchestrator_tools_with_valid_schemas(h: Harness) -> None:
    profile = json.loads(PROFILES.read_text())["orchestrator"]
    assert set(h.tools) == set(TOOL_NAMES) == {t["name"] for t in profile}
    assert len(h.tools) == 6
    schemas = {n: DirectFunctionWrapper(fn).to_function_schema() for n, fn in h.tools.items()}
    assert schemas["delegate"].required == ["agent", "task"]
    assert "edit_paths" in schemas["delegate"].properties


async def test_delegate_posts_payload_and_speaks_without_an_llm_run(h: Harness, n8n: N8n) -> None:
    turn_id = h.turns.user_turn("have scout look at kiwi")
    await h.tools["delegate"](h.params, agent="scout", task="Find kiwi notes", edit_paths=None)

    (req,) = n8n.requests
    assert str(req.url) == N8N_URL and req.headers["x-job-token"] == "jt"
    body = json.loads(req.content)
    job_id = body["job_id"]
    assert body == {
        "job_id": job_id,
        "agent": "scout",
        "task": "Find kiwi notes",
        "caller": "voice",
        "session_id": "voice:s1",
        "turn_id": turn_id,
        "edit_paths": [],
        "callback_url": f"http://voice-agent:7860/internal/jobs/{job_id}",
    }
    (frame,) = h.pushed
    assert isinstance(frame, TTSSpeakFrame) and frame.text == ON_IT
    assert frame.append_to_context is False
    ((result, props),) = h.results
    assert result["status"] == "started" and props.run_llm is False


async def test_delegate_turn_is_logged_before_the_webhook_fires(h: Harness, vault, fake) -> None:
    h.turns.user_turn("hello")
    await h.tools["delegate"](h.params, agent="scout", task="t")
    assert fake.bodies("/turns")[0]["turn_id"] == h.turns.last_user_turn_id


async def test_delegate_failure_speaks_the_canned_error(vault) -> None:
    h = Harness(vault, N8n(status=500))
    await h.tools["delegate"](h.params, agent="scout", task="t", edit_paths=["personal/a.md"])
    assert h.pushed[0].text == COULD_NOT_START
    ((result, props),) = h.results
    assert "error" in result and props.run_llm is False


async def test_vault_tools_call_vault_svc_with_the_session(h: Harness, fake: FakeVault) -> None:
    await h.tools["search_notes"](h.params, query="kiwi")
    await h.tools["read_note"](h.params, path="personal/a.md")
    await h.tools["write_note"](h.params, path="idea", text="x")
    h.turns.user_turn("and log it")  # the per-turn cap is 3 tool calls
    await h.tools["log_today"](h.params, text="did x")
    assert [p for p in fake.paths("POST") if p != "/turns"] == [
        "/tools/search_notes",
        "/tools/read_note",
        "/tools/write_note",
        "/tools/log_today",
    ]
    assert fake.bodies("/tools/write_note") == [{"path": "idea", "text": "x", "mode": "append"}]
    assert fake.headers[-1]["x-session"] == "voice:s1"
    assert all(r[1] is None for r in h.results)  # normal tools let the LLM run


async def test_confirm_flow_and_errors(h: Harness, fake: FakeVault) -> None:
    fake.tool_replies["write_note"] = (
        200,
        {"status": "needs_confirmation", "path": "personal/a.md", "token": "tok1"},
    )
    await h.tools["write_note"](h.params, path="personal/a.md", text="more")
    assert h.results[0][0]["token"] == "tok1" and "confirm_write" in h.results[0][0]["instruction"]

    fake.tool_replies["confirm_write"] = (
        409,
        {"error": {"code": "confirmation_invalid", "message": "Wait for a yes."}},
    )
    await h.tools["confirm_write"](h.params, token="tok1")
    assert h.results[1][0] == {"error": "Wait for a yes.", "code": "confirmation_invalid"}
    assert fake.bodies("/tools/confirm_write") == [{"token": "tok1"}]


async def test_fourth_tool_call_in_a_turn_is_refused_and_a_new_turn_resets(
    h: Harness, fake: FakeVault
) -> None:
    h.turns.user_turn("look things up")
    for _ in range(3):
        await h.tools["search_notes"](h.params, query="kiwi")
    await h.tools["read_note"](h.params, path="personal/a.md")
    refused = h.results[3][0]
    assert refused["code"] == "tool_limit" and "answer" in refused["error"]
    assert len(fake.bodies("/tools/search_notes")) == 3
    assert fake.bodies("/tools/read_note") == []

    h.turns.user_turn("next question")
    await h.tools["search_notes"](h.params, query="kiwi")
    assert "error" not in h.results[4][0]


async def test_third_concurrent_delegate_is_refused_until_a_job_finishes(vault, n8n: N8n) -> None:
    inflight = InflightJobs()
    h = Harness(vault, n8n, inflight=inflight)
    for i in range(2):
        h.turns.user_turn(f"job {i}")
        await h.tools["delegate"](h.params, agent="scout", task="t")
    h.turns.user_turn("third")
    await h.tools["delegate"](h.params, agent="scout", task="t")
    assert len(n8n.requests) == 2
    assert h.results[2][0]["code"] == "job_limit" and h.results[2][1] is None

    first = json.loads(n8n.requests[0].content)["job_id"]
    inflight.finish(first)  # what the n8n nudge does
    h.turns.user_turn("fourth")
    await h.tools["delegate"](h.params, agent="scout", task="t")
    assert len(n8n.requests) == 3


async def test_concurrent_delegates_with_one_slot_left_accept_exactly_one(vault, n8n: N8n) -> None:
    inflight = InflightJobs()
    inflight.add("j-busy")
    h = Harness(vault, n8n, inflight=inflight)
    h.turns.user_turn("two jobs")  # leaves a log tail, so delegate really awaits the flush
    await asyncio.gather(
        h.tools["delegate"](h.params, agent="scout", task="a"),
        h.tools["delegate"](h.params, agent="scout", task="b"),
    )
    assert len(n8n.requests) == 1
    assert sorted(r[0].get("code", "ok") for r in h.results) == ["job_limit", "ok"]


async def test_a_failed_delegate_gives_its_slot_back(vault) -> None:
    inflight = InflightJobs()
    h = Harness(vault, N8n(status=500), inflight=inflight)
    await h.tools["delegate"](h.params, agent="scout", task="t")
    assert not inflight._started


async def test_delegate_truncates_task_and_edit_paths(h: Harness, n8n: N8n) -> None:
    paths = [f"personal/{i}.md" for i in range(9)]
    await h.tools["delegate"](h.params, agent="scribe", task="a" * 5000, edit_paths=paths)
    body = json.loads(n8n.requests[0].content)
    assert len(body["task"]) == 2000 and body["edit_paths"] == paths[:5]


async def test_delegate_never_sends_an_empty_job_token(vault, n8n: N8n) -> None:
    h = Harness(vault, n8n, job_token="")
    await h.tools["delegate"](h.params, agent="scout", task="t")
    assert n8n.requests == [] and h.pushed[0].text == COULD_NOT_START


async def test_confirm_prompt_is_passed_through_to_be_read_verbatim(
    h: Harness, fake: FakeVault
) -> None:
    fake.tool_replies["write_note"] = (
        200,
        {
            "status": "needs_confirmation",
            "token": "t",
            "confirm_prompt": "Append 4 chars to personal/a.md: more?",
        },
    )
    await h.tools["write_note"](h.params, path="personal/a.md", text="more")
    result = h.results[0][0]
    assert result["confirm_prompt"] == "Append 4 chars to personal/a.md: more?"
    assert "word for word" in result["instruction"]
