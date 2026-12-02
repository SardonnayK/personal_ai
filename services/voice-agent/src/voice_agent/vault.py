"""Confined, markdown-only access to the notes vault.

Security boundary: every path from the LLM goes through ``Vault._resolve``. Writes
are further restricted to ``<vault>/<write_subdir>`` and disabled in read-only mode.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

MAX_READ_CHARS = 6000
MAX_WRITE_CHARS = 20_000
MAX_SEARCH_FILE_BYTES = 1_000_000
SNIPPET_RADIUS = 80
MAX_LIST_ENTRIES = 50


class VaultError(Exception):
    """A vault request was refused or failed; the message is safe to read to the LLM."""


@dataclass(slots=True)
class SearchHit:
    path: str
    snippet: str


class Vault:
    def __init__(self, root: Path, write_subdir: str = "AI Inbox", read_only: bool = False) -> None:
        self.root = root.resolve()
        self.write_subdir = write_subdir
        self.read_only = read_only

    # -- confinement -------------------------------------------------------------------

    def _resolve(self, rel: str, *, markdown: bool = True) -> Path:
        """Resolve ``rel`` to an absolute path guaranteed to be inside the vault."""
        if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
            raise VaultError("Path is empty or invalid.")
        rel = rel.strip()
        if PurePosixPath(rel).is_absolute() or PureWindowsPath(rel).is_absolute():
            raise VaultError("Absolute paths are not allowed; use a path relative to the vault.")
        parts = re.split(r"[\\/]+", rel)
        if ".." in parts:
            raise VaultError("'..' is not allowed in paths.")
        if markdown and not rel.lower().endswith(".md"):
            raise VaultError("Only .md notes are allowed.")
        resolved = (self.root / rel).resolve()
        if not resolved.is_relative_to(self.root):
            raise VaultError("Path escapes the vault.")
        return resolved

    def _resolve_dir(self, folder: str) -> Path:
        if not folder.strip() or folder.strip() in {".", "/"}:
            return self.root
        return self._resolve(folder, markdown=False)

    def _resolve_writable(self, rel: str) -> Path:
        if self.read_only:
            raise VaultError("The vault is read-only; writing is disabled.")
        path = self._resolve(rel)
        write_root = (self.root / self.write_subdir).resolve()
        if not write_root.is_relative_to(self.root) or not path.is_relative_to(write_root):
            raise VaultError(f"Writes are only allowed under '{self.write_subdir}/'.")
        return path

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _iter_notes(self, base: Path):
        """Yield .md files under ``base``, skipping hidden dirs and symlinks leaving the vault."""
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in sorted(filenames):
                if name.startswith(".") or not name.lower().endswith(".md"):
                    continue
                path = Path(dirpath, name).resolve()
                if path.is_relative_to(self.root) and path.is_file():
                    yield path

    # -- reads -------------------------------------------------------------------------

    def search(self, query: str, limit: int = 5) -> list[SearchHit]:
        needle = query.strip().lower()
        if not needle:
            raise VaultError("Search query is empty.")
        scored: list[tuple[int, SearchHit]] = []
        for path in self._iter_notes(self.root):
            name_hit = needle in path.stem.lower()
            snippet = ""
            if path.stat().st_size <= MAX_SEARCH_FILE_BYTES:
                text = path.read_text(encoding="utf-8", errors="replace")
                idx = text.lower().find(needle)
                if idx >= 0:
                    start = max(0, idx - SNIPPET_RADIUS)
                    end = idx + len(needle) + SNIPPET_RADIUS
                    snippet = " ".join(text[start:end].split())
            if name_hit or snippet:
                scored.append((0 if name_hit else 1, SearchHit(self._rel(path), snippet)))
        scored.sort(key=lambda item: item[0])  # stable: filename matches first
        return [hit for _, hit in scored[:limit]]

    def read(self, rel: str) -> str:
        path = self._resolve(rel)
        if not path.is_file():
            raise VaultError(f"Note not found: {rel}")
        text = path.read_text(encoding="utf-8", errors="replace")
        if len(text) > MAX_READ_CHARS:
            return text[:MAX_READ_CHARS] + f"\n[truncated; note is {len(text)} characters]"
        return text

    def list(self, folder: str = "") -> list[str]:
        base = self._resolve_dir(folder)
        if not base.is_dir():
            raise VaultError(f"Folder not found: {folder}")
        entries: list[str] = []
        for child in sorted(base.iterdir()):
            if child.name.startswith("."):
                continue
            resolved = child.resolve()
            if not resolved.is_relative_to(self.root):
                continue
            if resolved.is_dir():
                entries.append(self._rel(resolved) + "/")
            elif child.suffix.lower() == ".md":
                entries.append(self._rel(resolved))
            if len(entries) >= MAX_LIST_ENTRIES:
                break
        return entries

    # -- writes ------------------------------------------------------------------------

    def create(self, rel: str, text: str) -> str:
        self._check_text(text)
        path = self._resolve_writable(rel)
        if path.exists():
            raise VaultError(f"Note already exists: {rel}. Use append_to_note instead.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.parent.resolve().is_relative_to(self.root):
            raise VaultError("Path escapes the vault.")
        path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        return self._rel(path)

    def append(self, rel: str, text: str) -> str:
        self._check_text(text)
        path = self._resolve_writable(rel)
        if not path.is_file():
            raise VaultError(f"Note not found: {rel}. Use create_note to make a new one.")
        existing = path.read_text(encoding="utf-8", errors="replace")
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + text + ("" if text.endswith("\n") else "\n"))
        return self._rel(path)

    @staticmethod
    def _check_text(text: str) -> None:
        if not text.strip():
            raise VaultError("Text is empty.")
        if len(text) > MAX_WRITE_CHARS:
            raise VaultError(f"Text is too long (max {MAX_WRITE_CHARS} characters).")
