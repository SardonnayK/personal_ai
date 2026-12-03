"""Search behind a backend seam (D4).

``keyword`` is implemented. ``embed`` (nomic-embed-text, meaning-based search) is a documented
stub: it raises ``NotImplementedError`` and ``SearchService`` falls back to keyword, reporting the
backend that actually answered. To add it later: implement ``EmbedBackend.search`` (index notes
with the embedding model, rank by cosine similarity, return the same ``Hit`` shape), set
``available = True``, and set ``SEARCH_BACKEND=embed``. Nothing else changes: the tool signature
and the response shape are fixed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .policy import Vault, VaultError

MAX_SEARCH_FILE_BYTES = 1_000_000
SNIPPET_RADIUS = 80
MAX_RESULTS = 10
MATCH_FRACTION = 0.6
_PUNCT = ".,;:!?\"'()"
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "about",
        "as",
        "at",
        "be",
        "but",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    }
)


@dataclass(frozen=True, slots=True)
class Hit:
    path: str
    title: str
    snippet: str
    score: float


class SearchBackend(Protocol):
    name: str
    available: bool

    def search(self, query: str, area: str, limit: int) -> list[Hit]: ...


class KeywordBackend:
    name = "keyword"
    available = True

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def search(self, query: str, area: str, limit: int) -> list[Hit]:
        needle = query.strip().lower()
        raw = needle.split()
        # Drop stopwords, but never reduce a query to nothing.
        words = [w for w in raw if w.strip(_PUNCT) not in _STOPWORDS] or raw
        strict: list[Hit] = []
        loose: list[tuple[int, Hit]] = []
        for path in self.vault.iter_notes(area):
            text = ""
            if path.stat().st_size <= MAX_SEARCH_FILE_BYTES:
                text = path.read_text(encoding="utf-8", errors="replace")
            low = text.lower()
            stem = path.stem.lower()
            idx = low.find(needle)
            name_hit = needle in stem
            word_hits = sum(1 for w in words if w in low or w in stem)
            fraction = word_hits / len(words)
            if not (name_hit or idx >= 0 or word_hits):
                continue
            if idx < 0:
                idx = min((i for w in words if (i := low.find(w)) >= 0), default=0)
            start = max(0, idx - SNIPPET_RADIUS)
            snippet = " ".join(text[start : idx + len(needle) + SNIPPET_RADIUS].split())
            phrase = needle in low
            score = (2.0 if name_hit else 0.0) + (1.0 if phrase else 0.0) + fraction
            hit = Hit(self.vault.rel_of(path), _title(text, path), snippet, score)
            if name_hit or phrase or fraction >= MATCH_FRACTION:
                strict.append(hit)
            else:
                loose.append((word_hits, hit))
        if strict:
            found = strict
        else:  # nothing passed: OR match, most hits first
            loose.sort(key=lambda t: -t[0])
            found = [h for _, h in loose]
        found.sort(key=lambda h: -h.score)  # stable: path order breaks ties
        return found[:limit]


class EmbedBackend:
    """Stub seam for meaning-based search (nomic-embed-text). Not implemented (D4)."""

    name = "embed"
    available = False

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def search(self, query: str, area: str, limit: int) -> list[Hit]:
        raise NotImplementedError("embed search backend is not implemented; use keyword")


def _title(text: str, path: Path) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


class SearchService:
    def __init__(self, vault: Vault, backend: str = "keyword") -> None:
        self.keyword = KeywordBackend(vault)
        if backend == "embed":
            self.primary: SearchBackend = EmbedBackend(vault)
        elif backend == "keyword":
            self.primary = self.keyword
        else:
            raise ValueError(f"unknown SEARCH_BACKEND '{backend}' (keyword|embed)")

    @property
    def serving(self) -> str:
        """The backend that actually answers (what /health reports)."""
        return self.primary.name if self.primary.available else self.keyword.name

    def search(self, query: str, area: str = "") -> tuple[str, list[Hit]]:
        if not query.strip():
            raise VaultError("invalid_request", "Search query is empty.")
        if area not in ("", "personal", "project", "machine"):
            raise VaultError("invalid_request", "area must be '', personal, project or machine.")
        if self.primary.available:
            try:
                return self.primary.name, self.primary.search(query, area, MAX_RESULTS)
            except NotImplementedError:
                pass
        return self.keyword.name, self.keyword.search(query, area, MAX_RESULTS)
