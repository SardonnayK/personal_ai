"""Context handling for the voice orchestrator: system message, pending block, trimmer."""

from __future__ import annotations

import json
from typing import Any

from loguru import logger
from pipecat.processors.aggregators.llm_context import LLMContext

from voice_agent.vaultclient import VaultClient, VaultError

PENDING_HEADING = "## Pending results"
MAX_CONTEXT_TOKENS = 7600
TOOL_SCHEMA_TOKENS = 800  # the 6 tool schemas ride along with every request
NO_THINK = "/no_think"

FALLBACK_PROMPT = (
    "You are Sol, the owner's thinking partner, talking by voice. Speak in one to three short "
    "plain sentences, no lists or markdown. Never invent what a note says. If a tool returns an "
    "error, say so plainly."
)


def estimate_tokens(text: str) -> int:
    return int(len(text) / 3.5) + 1


def _message_tokens(message: Any) -> int:
    content = message.get("content")
    if isinstance(content, str) and not message.get("tool_calls"):
        return estimate_tokens(content) + 4
    return estimate_tokens(json.dumps(message, default=str)) + 4  # tool calls, content parts


def estimate_context_tokens(messages: list[Any]) -> int:
    return sum(_message_tokens(m) for m in messages) + TOOL_SCHEMA_TOKENS


def trim_messages(messages: list[Any], limit: int = MAX_CONTEXT_TOKENS) -> list[Any]:
    """Drop the oldest turns to fit ``limit``. The system message and the newest user message
    with everything after it (its tool calls and results) always stay."""
    head = messages[:1] if messages and messages[0].get("role") == "system" else []
    rest = list(messages[len(head) :])
    last_user = max((i for i, m in enumerate(rest) if m.get("role") == "user"), default=0)
    start = 0
    while start < last_user and estimate_context_tokens(head + rest[start:]) > limit:
        start += 1
        # Never start on an orphaned tool result or tool-call reply.
        while start < last_user and rest[start].get("role") != "user":
            start += 1
    return head + rest[start:]


def split_pending(system_message: str) -> tuple[str, str]:
    """Split vault-svc's system message into (base, pending block lines)."""
    marker = "\n\n" + PENDING_HEADING + "\n"
    base, sep, block = system_message.rpartition(marker)
    if not sep:
        return system_message, ""
    return base, block.strip()


def compose(base: str, block: str) -> str:
    return f"{base}\n\n{PENDING_HEADING}\n{block}" if block else base


class ContextManager:
    """Owns the system message: refreshes the pending block and trims before every LLM run."""

    def __init__(self, vault: VaultClient, *, no_think: bool) -> None:
        self._vault = vault
        self._no_think = no_think
        self.base = FALLBACK_PROMPT
        self.block = ""
        self.shown: set[str] = set()  # pending job ids this session has been shown

    async def load(self, session: str) -> dict[str, Any]:
        """Fetch the prompt from vault-svc; use a minimal fallback if it is down."""
        try:
            prompt = await self._vault.get_prompt(session)
            self.set_system_message(prompt["system_message"])
            self.shown.update(str(i) for i in prompt.get("pending_ids") or [])
        except (VaultError, KeyError) as exc:
            logger.error(f"could not load the system prompt from vault-svc, using fallback: {exc}")
            self.set_system_message(FALLBACK_PROMPT)
            return {}
        return prompt

    def set_system_message(self, system_message: str) -> None:
        base, self.block = split_pending(system_message)
        self.base = f"{NO_THINK}\n{base}" if self._no_think else base

    @property
    def system_message(self) -> str:
        return compose(self.base, self.block)

    async def refresh_pending(self) -> None:
        try:
            body = await self._vault.pending_block()
            self.block = body.get("block", "").strip()
            self.shown.update(str(i) for i in body.get("ids") or [])
        except VaultError as exc:
            logger.warning(f"pending refresh failed, keeping the last block: {exc}")

    def apply(self, context: LLMContext) -> None:
        messages = list(context.messages)
        system = {"role": "system", "content": self.system_message}
        if messages and messages[0].get("role") == "system":
            messages[0] = system
        else:
            messages.insert(0, system)
        context.set_messages(trim_messages(messages))

    async def prepare(self, *contexts: LLMContext) -> None:
        """Called before each LLM run, on the shared context and any provisional copy."""
        await self.refresh_pending()
        for context in contexts:
            self.apply(context)
