"""Vault confinement and the zone write policy (agent-v1.md section 8).

``Vault`` is the confined filesystem layer. Its path handling was carried over from the
voice-agent's original vault module: every path from a caller goes
through ``Vault.normalize`` and ``Vault.abspath`` before any I/O.

``ZonePolicy.decide`` is the one place that says what a caller may write.
"""

from __future__ import annotations

import os
import re
import secrets
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

ZONES = ("personal", "project", "machine")
MAX_READ_CHARS = 4000
MAX_WRITE_CHARS = 20_000
MAX_LIST_ENTRIES = 50
GRANT_TTL = timedelta(minutes=30)
MAX_GRANT_PATHS = 5
BARE_NAME_MIN = 4
JOB_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_BAD_CHARS = frozenset(':<>"|?*')
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{d}{n}" for d in ("COM", "LPT") for n in "123456789\u00b9\u00b2\u00b3"}
)


def check_job(job: str | None) -> str | None:
    """A job id fit for log, journal and report lines, or ``invalid_request``."""
    if job is not None and not JOB_ID.fullmatch(job):
        raise VaultError("invalid_request", "job must match ^[A-Za-z0-9._-]{1,64}$.")
    return job


def _check_component(part: str) -> None:
    if "~" in part or part.startswith("."):
        raise VaultError("invalid_request", "Hidden, '~' and escaped components are refused.")
    if any(c in _BAD_CHARS or unicodedata.category(c) in ("Cc", "Cf") for c in part):
        raise VaultError("invalid_request", "Reserved or control characters in a path component.")
    if part.endswith((".", " ")):
        raise VaultError("invalid_request", "A component may not end with a dot or space.")
    for c in part:  # look-alikes (long s, dotless i, Kelvin sign, fullwidth): policy folds them to
        # ASCII but the filesystem keeps them distinct, so a path could split policy from disk
        if ord(c) > 127 and any(
            len(f) == 1 and f.isascii()
            for f in (c.casefold(), c.upper(), unicodedata.normalize("NFKC", c))
        ):
            raise VaultError("invalid_request", "Look-alikes of ASCII letters are refused.")
    if part.split(".", 1)[0].rstrip().upper() in _RESERVED:
        raise VaultError("invalid_request", "Reserved device names are refused.")


_STATUS = {
    "agent_not_found": 404,
    "agent_invalid": 422,
    "agent_disabled": 409,
    "not_subagent": 409,
    "grant_denied": 422,
    "write_not_granted": 403,
    "write_forbidden": 403,
    "forbidden_scope": 403,
    "unauthorized": 401,
    "not_found": 404,
    "invalid_request": 422,
    "confirmation_invalid": 409,
    "conflict": 409,
    "internal": 500,
}


class VaultError(Exception):
    """A request was refused or failed. ``code`` is one of run-subagent.md section 3."""

    def __init__(self, code: str, message: str, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.status = _STATUS[code]

    def body(self) -> dict[str, object]:
        err: dict[str, object] = {"code": self.code, "message": self.message}
        if self.details:
            err["details"] = self.details
        return {"error": err}


class Vault:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._listdir = os.listdir

    # -- confinement ---------------------------------------------------------------------

    def normalize(self, rel: str, *, markdown: bool = True) -> str:
        """Return a clean vault-relative POSIX path, or raise ``invalid_request``."""
        if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
            raise VaultError("invalid_request", "Path is empty or invalid.")
        rel = unicodedata.normalize("NFC", rel.strip())
        if PurePosixPath(rel).is_absolute() or PureWindowsPath(rel).is_absolute():
            raise VaultError("invalid_request", "Absolute paths are not allowed.")
        parts = [p for p in re.split(r"[\\/]+", rel) if p not in ("", ".")]
        if not parts:
            raise VaultError("invalid_request", "Path is empty or invalid.")
        if ".." in parts:
            raise VaultError("invalid_request", "'..' is not allowed in paths.")
        for p in parts:
            _check_component(p)
        if parts[0] not in ZONES:
            raise VaultError(
                "invalid_request", f"Paths must start with one of: {', '.join(ZONES)}."
            )
        if markdown and not parts[-1].lower().endswith(".md"):
            raise VaultError("invalid_request", "Only .md notes are allowed.")
        return "/".join(parts)

    def abspath(self, rel: str, *, markdown: bool = True) -> Path:
        clean = self.normalize(rel, markdown=markdown)
        self._require_verbatim(clean)
        resolved = (self.root / clean).resolve()
        if not resolved.is_relative_to(self.root):
            raise VaultError("invalid_request", "Path escapes the vault.")
        return resolved

    def _require_verbatim(self, clean: str) -> None:
        """Existing components must be listed verbatim (refuses case, 8.3 and other aliases)."""
        cur = self.root
        for part in clean.split("/"):
            nxt = cur / part
            if not os.path.lexists(nxt):
                return
            if part not in self._listdir(cur):
                raise VaultError("invalid_request", "Path does not match the stored name exactly.")
            cur = nxt

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    # -- reads ---------------------------------------------------------------------------

    def is_file(self, rel: str) -> bool:
        return self.abspath(rel).is_file()

    def read(self, rel: str, limit: int | None = None) -> tuple[str, bool]:
        path = self.abspath(rel)
        if not path.is_file():
            raise VaultError("not_found", f"Note not found: {rel}")
        text = path.read_text(encoding="utf-8", errors="replace")
        if limit is not None and len(text) > limit:
            return text[:limit], True
        return text, False

    def read_if_exists(self, rel: str) -> str:
        path = self.abspath(rel)
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

    def list(self, folder: str = "", limit: int = MAX_LIST_ENTRIES) -> list[str]:
        if not folder.strip() or folder.strip() in {".", "/"}:
            return [f"{z}/" for z in ZONES if (self.root / z).is_dir()]
        base = self.abspath(folder, markdown=False)
        if not base.is_dir():
            raise VaultError("not_found", f"Folder not found: {folder}")
        entries: list[str] = []
        for child in sorted(base.iterdir()):
            if child.name.startswith("."):
                continue
            resolved = child.resolve()
            if not resolved.is_relative_to(self.root):
                continue
            if resolved.is_dir():
                entries.append(self._rel(base / child.name) + "/")
            elif child.suffix.lower() == ".md":
                entries.append(self._rel(base / child.name))
            if len(entries) >= limit:
                break
        return entries

    def iter_notes(self, area: str = "") -> Iterator[Path]:
        """Yield .md files under the zones (or one zone), skipping hidden dirs and escapes."""
        zones = [area] if area in ZONES else list(ZONES)
        for zone in zones:
            base = self.root / zone
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                for name in sorted(filenames):
                    if name.startswith(".") or not name.lower().endswith(".md"):
                        continue
                    path = Path(dirpath, name).resolve()
                    if path.is_relative_to(self.root) and path.is_file():
                        yield path

    def rel_of(self, path: Path) -> str:
        return self._rel(path)

    # -- writes (no policy here: callers decide first) -----------------------------------

    def _create_exclusive(self, rel: str, text: str) -> str:
        """Create a new note; ``open("x")`` is atomic, so exactly one racing creator wins."""
        path = self.abspath(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.parent.resolve().is_relative_to(self.root):
            raise VaultError("invalid_request", "Path escapes the vault.")
        with path.open("x", encoding="utf-8") as fh:
            fh.write(_nl(text))
        return self._rel(path)

    def create(self, rel: str, text: str) -> str:
        try:
            return self._create_exclusive(rel, text)
        except FileExistsError:
            raise VaultError("invalid_request", f"Note already exists: {rel}") from None

    def append(self, rel: str, text: str) -> str:
        path = self.abspath(rel)
        if not path.is_file():
            raise VaultError("not_found", f"Note not found: {rel}")
        existing = path.read_text(encoding="utf-8", errors="replace")
        prefix = "" if not existing or existing.endswith("\n") else "\n"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + _nl(text))
        return self._rel(path)

    def append_or_create(self, rel: str, text: str) -> str:
        try:
            return self._create_exclusive(rel, text)
        except FileExistsError:
            return self.append(rel, text)

    def replace(self, rel: str, text: str) -> str:
        """Atomically replace (or create) a note."""
        path = self.abspath(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.parent.resolve().is_relative_to(self.root):
            raise VaultError("invalid_request", "Path escapes the vault.")
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(_nl(text), encoding="utf-8")
        tmp.replace(path)
        return self._rel(path)


def _nl(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def check_text(text: str) -> None:
    if not text.strip():
        raise VaultError("invalid_request", "Text is empty.")
    if len(text) > MAX_WRITE_CHARS:
        raise VaultError("invalid_request", f"Text is too long (max {MAX_WRITE_CHARS} characters).")


def frontmatter_agent(text: str) -> str | None:
    """The ``agent:`` value of a note's frontmatter, or None (human notes have none)."""
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    m = re.search(r"^agent:\s*(\S+)\s*$", text[3:end], re.MULTILINE)
    return m.group(1).strip("\"'").casefold() if m else None


# -- grants ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Grant:
    grant_id: str
    agent: str
    job_id: str
    session_id: str
    turn_id: str
    paths: tuple[str, ...]
    expires_at: datetime


class GrantStore:
    """In-memory scoped write grants (30 minute TTL, revoked when the job ends)."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._grants: dict[str, Grant] = {}

    def issue(
        self, agent: str, job_id: str, session_id: str, turn_id: str, paths: list[str]
    ) -> Grant:
        grant = Grant(
            grant_id="g-" + secrets.token_hex(8),
            agent=agent,
            job_id=job_id,
            session_id=session_id,
            turn_id=turn_id,
            paths=tuple(paths),
            expires_at=self._clock() + GRANT_TTL,
        )
        self.purge()
        self._grants[grant.grant_id] = grant
        return grant

    def purge(self) -> int:
        """Drop expired grants; returns how many."""
        now = self._clock()
        dead = [k for k, g in list(self._grants.items()) if g.expires_at <= now]
        for k in dead:
            self._grants.pop(k, None)
        return len(dead)

    def revoke(self, grant_id: str) -> None:
        self._grants.pop(grant_id, None)

    def get(self, grant_id: str | None) -> Grant | None:
        if not grant_id:
            return None
        grant = self._grants.get(grant_id)
        if grant and grant.expires_at <= self._clock():
            self._grants.pop(grant_id, None)
            return None
        return grant


def _loose(name: str) -> str:
    """A regex for ``name`` where '-', '_' and space are interchangeable."""
    return r"[-_ ]+".join(re.escape(p) for p in re.split(r"[-_ ]+", name.casefold()) if p)


def is_named(path: str, turn_text: str, *, bare_ok: bool = False) -> bool:
    """True when the user turn names the note.

    Always accepted: the full path (with or without .md), folder plus basename, or a
    ``[[link]]`` to the basename or path. The bare basename counts only with ``bare_ok``
    (unique across personal/** and at least BARE_NAME_MIN characters; the caller decides).
    '-', '_' and space are equivalent.
    """
    text = turn_text.casefold()
    low = path.casefold().removesuffix(".md")
    parts = low.split("/")
    base = parts[-1]
    cands = {low, "/".join(parts[-2:])}
    if bare_ok:
        cands.add(base)
    for cand in cands:
        if cand and re.search(rf"(?<![\w/-]){_loose(cand)}(?:\.md)?(?![\w-])", text):
            return True
    return any(
        re.search(rf"\[\[\s*(?:{_loose(c)})(?:\.md)?\s*(?:[|#][^\]]*)?\]\]", text)
        for c in (low, base)
    )


# -- zone policy -------------------------------------------------------------------------


@dataclass(frozen=True)
class Actor:
    name: str
    role: Literal["orchestrator", "subagent"]
    profile: Literal["orchestrator", "reader", "writer"]


@dataclass(frozen=True)
class Decision:
    action: Literal["create", "append", "replace", "confirm"]
    path: str
    via: str = "own"  # audit label: "own", "confirm" or "grant:<id>"


_AGENT_FILES = {"agent.md", "memory.md", "memory.prev.md"}
_OWN_TOP = {"index.md", "agent.proposed.md"}
_OWN_DIRS = {"journal", "notes"}


class ZonePolicy:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def decide(
        self,
        actor: Actor,
        rel: str,
        mode: str,
        *,
        grant: Grant | None = None,
        job: str | None = None,
        session: str | None = None,
        confirmed: bool = False,
    ) -> Decision:
        """Decide what ``write_note`` may do, or raise ``VaultError``."""
        if actor.profile == "reader":
            raise VaultError("write_forbidden", "The reader profile cannot write.")
        if mode not in ("append", "replace"):
            raise VaultError("invalid_request", "mode must be 'append' or 'replace'.")
        # decide on the path the filesystem resolves to (symlinks, aliases), not the spelling
        path = self.vault.normalize(self.vault.rel_of(self.vault.abspath(rel)))
        parts = path.split("/")
        low = [p.casefold() for p in parts]
        exists = self.vault.is_file(path)
        me = actor.name.casefold()

        if low[0] == "machine":
            return self._machine(actor, path, parts, low, exists, mode, me)
        if len(parts) < 2:
            raise VaultError("write_forbidden", "Write inside a folder of the zone.")
        if low[0] == "personal" and low[1] == "daily":
            raise VaultError("write_forbidden", "Daily notes are written with log_today.")

        if not exists:
            if actor.role == "subagent" and low[0] == "personal" and low[1] != "inbox":
                raise VaultError(
                    "write_forbidden", "Subagents create new personal notes in personal/inbox only."
                )
            return Decision("create", path)

        # Existing note outside machine/.
        if (
            grant
            and actor.role == "subagent"
            and low[0] == "personal"
            and grant.agent.casefold() == me
            and job is not None
            and grant.job_id == job
            and session is not None
            and grant.session_id == session
            and path in grant.paths
        ):
            return Decision(mode, path, f"grant:{grant.grant_id}")  # type: ignore[arg-type]
        if frontmatter_agent(self.vault.read_if_exists(path)) == me:
            if mode == "replace":
                raise VaultError("write_not_granted", "replace needs a write grant.")
            return Decision("append", path)
        if actor.role == "orchestrator":
            if mode == "replace":
                raise VaultError("write_forbidden", "The orchestrator never replaces a note.")
            return Decision("append" if confirmed else "confirm", path, "confirm")
        raise VaultError(
            "write_not_granted",
            f"{path} is an existing note the owner did not ask you to edit. "
            "Write a suggestion note to personal/inbox instead.",
        )

    def _machine(
        self,
        actor: Actor,
        path: str,
        parts: list[str],
        low: list[str],
        exists: bool,
        mode: str,
        me: str,
    ) -> Decision:
        if low[-1] in _AGENT_FILES and len(low) > 1 and low[1] == "agents":
            raise VaultError("write_forbidden", f"{parts[-1]} is never written by an agent tool.")
        if len(low) >= 4 and low[1] == "agents":
            if low[2] != me:
                raise VaultError("write_forbidden", "Another agent's folder is read-only.")
            rest = low[3:]
            ok = (len(rest) == 1 and rest[0] in _OWN_TOP) or (
                len(rest) >= 2 and rest[0] in _OWN_DIRS
            )
            if not ok:
                raise VaultError(
                    "write_forbidden",
                    "In your own folder you may write journal/, notes/, index.md "
                    "and agent.proposed.md only.",
                )
            if not exists:
                return Decision("create", path)
            return Decision(mode, path)  # type: ignore[arg-type]
        if len(low) >= 3 and low[1] == "shared":
            if low[2:] == ["user.md"]:
                raise VaultError("write_forbidden", "user.md is written only by consolidation.")
            if not exists:
                return Decision("create", path)
            if mode == "replace":
                raise VaultError("write_not_granted", "replace needs a write grant.")
            return Decision("append", path)
        raise VaultError("write_forbidden", "That part of machine/ is not writable.")
