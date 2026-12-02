"""Async HTTP client for vault-svc (the only way the voice agent touches the vault).

Every request carries the voice token. Errors are normalised to ``VaultError`` with the
contract's ``{"error": {code, message}}`` shape so tools can hand them to the model.
"""

from __future__ import annotations

from typing import Any

import httpx

AGENT = "sol"
HEAD = "voice"


class VaultError(Exception):
    def __init__(self, code: str, message: str, status: int = 0) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.status = status


class VaultClient:
    def __init__(
        self, base_url: str, token: str, *, client: httpx.AsyncClient | None = None
    ) -> None:
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0))
        self._base = base_url.rstrip("/")
        self._token = token

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        session: str | None = None,
    ) -> dict[str, Any]:
        if not self._token:
            raise VaultError("unauthorized", "no vault-svc token is configured")
        headers = {"Authorization": f"Bearer {self._token}", "X-Caller-Agent": AGENT}
        if session:
            headers["X-Session"] = session
            headers["X-Source"] = HEAD
        try:
            resp = await self._client.request(
                method, self._base + path, json=json, params=params, headers=headers
            )
        except httpx.HTTPError as exc:
            raise VaultError("unreachable", f"vault-svc request failed: {exc!r}") from exc
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                raise VaultError(
                    str(err.get("code", "internal")),
                    str(err.get("message", "")),
                    resp.status_code,
                )
            raise VaultError(
                "internal", f"vault-svc answered HTTP {resp.status_code}", resp.status_code
            )
        return body if isinstance(body, dict) else {}

    async def get_prompt(self, session: str) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/agents/{AGENT}/prompt",
            params={"instance": "voice", "head": HEAD, "session": session},
            session=session,
        )

    async def pending_block(self) -> dict[str, Any]:
        return await self._request("GET", "/pending/block")

    async def oldest_pending(self, exclude: set[str]) -> dict[str, Any] | None:
        """Oldest undelivered result not in ``exclude`` (any origin session or head)."""
        body = await self._request("GET", "/pending", params={"status": "pending", "limit": 50})
        for row in body.get("results", []):
            if row.get("job_id") not in exclude:
                return row
        return None

    async def mark_delivered(self, job_id: str, session: str) -> None:
        await self._request(
            "POST", f"/pending/{job_id}/delivered", json={"head": HEAD, "session": session}
        )

    async def post_turn(
        self, session: str, role: str, text: str, turn_id: str | None = None
    ) -> None:
        body: dict[str, Any] = {
            "agent": AGENT,
            "head": HEAD,
            "session": session,
            "role": role,
            "text": text[:4000],
        }
        if turn_id:
            body["turn_id"] = turn_id
        await self._request("POST", "/turns", json=body, session=session)

    async def tool(self, name: str, payload: dict[str, Any], session: str) -> dict[str, Any]:
        return await self._request("POST", f"/tools/{name}", json=payload, session=session)
