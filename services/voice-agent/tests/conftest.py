"""A fake vault-svc (httpx.MockTransport) shared by the voice-agent tests."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from voice_agent.vaultclient import VaultClient

TOKEN = "voice-token"
PROMPT = (
    "You are Sol.\n\n## Recent conversation\n- a\n\n## Pending results\n- [j-old] scout: x -> y"
)


def job(job_id: str, agent: str = "scout", summary: str = "done it") -> dict[str, Any]:
    return {
        "job_id": job_id,
        "agent": agent,
        "task": "t",
        "status": "done",
        "summary": summary,
        "path": None,
        "caller": "voice",
        "session_id": "voice:old",
        "state": "pending",
    }


class FakeVault:
    def __init__(self) -> None:
        self.pending: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str, Any]] = []
        self.headers: list[httpx.Headers] = []
        self.queries: list[dict[str, str]] = []
        self.prompt: dict[str, Any] = {
            "system_message": PROMPT,
            "greeting": "Sol here.",
            "tts_voice": "af_heart",
        }
        self.tool_replies: dict[str, tuple[int, dict[str, Any]]] = {}
        self.fail_prompt = False

    def block(self) -> dict[str, Any]:
        rows = self.pending
        lines = [f"- [{r['job_id']}] {r['agent']}: {r['task']} -> {r['summary']}" for r in rows]
        return {"block": "\n".join(lines), "ids": [r["job_id"] for r in rows], "count": len(rows)}

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        self.headers.append(request.headers)
        self.queries.append(dict(request.url.params))
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"error": {"code": "unauthorized", "message": "no"}})
        if path == "/agents/sol/prompt":
            if self.fail_prompt:
                return httpx.Response(500, json={"error": {"code": "internal", "message": "x"}})
            return httpx.Response(200, json=self.prompt)
        if path == "/pending/block":
            return httpx.Response(200, json=self.block())
        if path == "/pending":
            return httpx.Response(200, json={"results": self.pending})
        if path.startswith("/pending/") and path.endswith("/delivered"):
            job_id = path.split("/")[2]
            self.pending = [r for r in self.pending if r["job_id"] != job_id]
            return httpx.Response(200, json={"job_id": job_id, "state": "delivered"})
        if path == "/turns":
            return httpx.Response(200, json={"turn_id": body.get("turn_id", "t")})
        if path.startswith("/tools/"):
            name = path.removeprefix("/tools/")
            status, reply = self.tool_replies.get(name, (200, {"path": "personal/inbox/x.md"}))
            return httpx.Response(status, json=reply)
        return httpx.Response(404, json={"error": {"code": "not_found", "message": path}})

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _ in self.calls if method in (None, m)]

    def bodies(self, path: str) -> list[Any]:
        return [b for _, p, b in self.calls if p == path]


@pytest.fixture
def fake() -> FakeVault:
    return FakeVault()


@pytest.fixture
async def vault(fake: FakeVault):
    client = VaultClient(
        "http://vault-svc:8080",
        TOKEN,
        client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)),
    )
    yield client
    await client.aclose()
