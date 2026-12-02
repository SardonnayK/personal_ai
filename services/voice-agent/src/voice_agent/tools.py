"""Vault tools exposed to the LLM as Pipecat direct functions.

Each function is async with ``params`` first; Pipecat derives the tool schema from the
signature and the docstring ``Args`` section. Errors are returned as ``{"error": ...}``
so the model can tell the user instead of the call failing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from pipecat.services.llm_service import FunctionCallParams

from voice_agent.vault import Vault, VaultError


async def _run(params: FunctionCallParams, fn: Callable[[], Any]) -> None:
    try:
        result = await asyncio.to_thread(fn)
    except VaultError as exc:
        result = {"error": str(exc)}
    await params.result_callback(result)


def build_tools(vault: Vault) -> list[Callable[..., Any]]:
    async def search_notes(params: FunctionCallParams, query: str):
        """Search the user's notes by filename and content (case-insensitive).

        Args:
            query: Word or phrase to look for.
        """
        await _run(
            params,
            lambda: {
                "results": [{"path": h.path, "snippet": h.snippet} for h in vault.search(query)]
            },
        )

    async def read_note(params: FunctionCallParams, path: str):
        """Read a note. Long notes are truncated.

        Args:
            path: Note path relative to the vault, ending in .md.
        """
        await _run(params, lambda: {"path": path, "text": vault.read(path)})

    async def list_notes(params: FunctionCallParams, folder: str = ""):
        """List notes and subfolders in a vault folder.

        Args:
            folder: Folder relative to the vault; empty for the top level.
        """
        await _run(params, lambda: {"entries": vault.list(folder)})

    async def append_to_note(params: FunctionCallParams, path: str, text: str):
        """Append text to an existing note. Only allowed in the writable folder: {folder}.

        Args:
            path: Note path relative to the vault, inside the writable folder, ending in .md.
            text: Text to append.
        """
        await _run(params, lambda: {"appended_to": vault.append(path, text)})

    async def create_note(params: FunctionCallParams, path: str, text: str):
        """Create a new note. Only allowed in the writable folder: {folder}.

        Args:
            path: New note path relative to the vault, inside the writable folder, ending in .md.
            text: Note content.
        """
        await _run(params, lambda: {"created": vault.create(path, text)})

    for fn in (append_to_note, create_note):
        fn.__doc__ = (fn.__doc__ or "").replace("{folder}", f"{vault.write_subdir}/")

    return [search_notes, read_note, list_notes, append_to_note, create_note]
