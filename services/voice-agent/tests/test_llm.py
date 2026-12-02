import json

import httpx
import pytest
from openai import AsyncOpenAI
from pipecat.processors.aggregators.llm_context import LLMContext

from voice_agent.bot import make_llm
from voice_agent.config import Settings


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
