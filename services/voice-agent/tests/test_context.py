from pipecat.processors.aggregators.llm_context import LLMContext

from voice_agent.context import (
    MAX_CONTEXT_TOKENS,
    NO_THINK,
    ContextManager,
    estimate_context_tokens,
    trim_messages,
)

from .conftest import PROMPT, FakeVault, job


async def test_system_message_comes_from_vault_svc_and_is_first(vault, fake: FakeVault) -> None:
    mgr = ContextManager(vault, no_think=False)
    prompt = await mgr.load("voice:s1")
    assert prompt["greeting"] == "Sol here."
    assert fake.calls[0][1] == "/agents/sol/prompt"
    ctx = LLMContext(messages=[{"role": "user", "content": "hi"}])
    mgr.apply(ctx)
    assert ctx.messages[0] == {"role": "system", "content": PROMPT}
    assert ctx.messages[1]["role"] == "user"


async def test_prompt_request_is_for_sol_on_the_voice_head(vault, fake: FakeVault) -> None:
    await ContextManager(vault, no_think=False).load("voice:s1")
    assert fake.queries[0] == {"instance": "voice", "head": "voice", "session": "voice:s1"}
    assert fake.headers[0]["authorization"] == "Bearer voice-token"


async def test_pending_block_is_refreshed_each_run(vault, fake: FakeVault) -> None:
    mgr = ContextManager(vault, no_think=False)
    await mgr.load("voice:s1")
    ctx = LLMContext(messages=[{"role": "system", "content": mgr.system_message}])
    fake.pending = [job("j-1"), job("j-2")]
    await mgr.prepare(ctx)
    text = ctx.messages[0]["content"]
    assert text.count("## Pending results") == 1
    assert "[j-1]" in text and "[j-2]" in text and "[j-old]" not in text
    fake.pending = []
    await mgr.prepare(ctx)
    assert "Pending results" not in ctx.messages[0]["content"]
    assert ctx.messages[0]["content"].startswith("You are Sol.")


async def test_fallback_prompt_when_vault_svc_is_down(vault, fake: FakeVault) -> None:
    fake.fail_prompt = True
    mgr = ContextManager(vault, no_think=False)
    assert await mgr.load("voice:s1") == {}
    assert mgr.system_message.startswith("You are Sol")


async def test_qwen3_gets_no_think_in_the_system_message(vault) -> None:
    mgr = ContextManager(vault, no_think=True)
    await mgr.load("voice:s1")
    assert mgr.system_message.startswith(NO_THINK)


def test_trimmer_keeps_context_at_or_under_the_limit() -> None:
    messages = [{"role": "system", "content": "s" * 3000}]
    for i in range(120):
        messages.append({"role": "user", "content": f"question {i} " + "x" * 300})
        messages.append({"role": "assistant", "content": "answer " + "y" * 300})
    assert estimate_context_tokens(messages) > MAX_CONTEXT_TOKENS
    out = trim_messages(messages)
    assert estimate_context_tokens(out) <= MAX_CONTEXT_TOKENS
    assert out[0]["role"] == "system" and out[1]["role"] == "user"
    assert out[-1] == messages[-1]


def test_trimmer_never_starts_on_an_orphaned_tool_result() -> None:
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "old " * 5000}]
    messages += [
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function"}]},
        {"role": "tool", "tool_call_id": "1", "content": "r" * 200},
        {"role": "user", "content": "latest"},
    ]
    out = trim_messages(messages, limit=1500)
    assert [m["role"] for m in out] == ["system", "user"]
    assert out[1]["content"] == "latest"


def test_trimmer_never_trims_past_the_newest_user_turn() -> None:
    messages: list[dict] = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "find it"},
    ]
    for i in range(3):
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": str(i), "type": "function"}],
            }
        )
        messages.append({"role": "tool", "tool_call_id": str(i), "content": "r" * 12000})
    assert estimate_context_tokens(messages) > MAX_CONTEXT_TOKENS
    out = trim_messages(messages)
    assert out == messages
    assert out[1]["content"] == "find it"


def test_small_context_is_untouched() -> None:
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]
    assert trim_messages(messages) == messages
