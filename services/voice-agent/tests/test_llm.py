import json

import httpx
import pytest
from openai import AsyncOpenAI
from pipecat.processors.aggregators.llm_context import LLMContext

from voice_agent.bot import make_llm
from voice_agent.config import Settings


async def test_tools_see_the_new_turn_id_before_inference_starts(vault, fake) -> None:
    """The turn is registered when its LLMContextUserTurnFrame reaches the LLM, i.e. ahead of
    the LLMContextFrame, whether or not on_user_turn_stopped has run."""
    from pipecat.frames.frames import LLMContextUserTurnFrame
    from pipecat.tests.utils import run_test

    from voice_agent.jobs import TurnLogger

    turns = TurnLogger(vault, "voice:s1")
    seen: list[str | None] = []
    llm = make_llm(Settings(), None, turns.user_turn)
    original = llm._on_user_turn

    def record(text: str) -> None:
        original(text)
        seen.append(turns.last_user_turn_id)

    llm._on_user_turn = record
    await run_test(
        llm,
        frames_to_send=[LLMContextUserTurnFrame(text="hello", timestamp="2026-01-01T00:00:00Z")],
    )
    await turns.flush()
    assert seen and seen[0] is not None
    assert fake.bodies("/turns")[0]["turn_id"] == seen[0]
    assert fake.bodies("/turns")[0]["text"] == "hello"


async def request_body(model: str) -> dict:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, content=b"data: [DONE]\n\n")

    llm = make_llm(Settings(local_model=model))
    llm._client = AsyncOpenAI(
        api_key="ollama",
        base_url="http://ollama:11434/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    await llm.get_chat_completions(LLMContext(messages=[{"role": "user", "content": "hi"}]))
    return seen


@pytest.mark.parametrize(("model", "expected"), [("qwen3:8b", "none"), ("llama3.1:8b", None)])
async def test_reasoning_effort_only_for_qwen3(model: str, expected: str | None) -> None:
    body = await request_body(model)

    assert body["model"] == model
    assert body.get("reasoning_effort") == expected
