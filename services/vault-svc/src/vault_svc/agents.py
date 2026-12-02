"""agent/1 parser and validator (agent-v1.md sections 2-3).

One parser serves runtime loading and ``vault-svc validate``. Invalid definitions are skipped,
never half-loaded; an invalid or missing orchestrator leaves ``Snapshot.orchestrator`` empty.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

SLUG = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
_DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAYS_RE = re.compile(
    r"^(daily|weekdays|weekends|(mon|tue|wed|thu|fri|sat|sun)(,(mon|tue|wed|thu|fri|sat|sun))*)$"
)
_AT_RE = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

VOICE_BRIEF_MAX_TOKENS = 400
LOCAL_BODY_MAX_TOKENS = 1200
CLOUD_BODY_WARN_TOKENS = 4000


def est_tokens(text: str) -> int:
    return -(-len(text) // 4)


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")
    at: str
    days: str
    task: str = Field(min_length=1, max_length=600)

    @field_validator("at")
    @classmethod
    def _at(cls, v: str) -> str:
        if not _AT_RE.match(v):
            raise ValueError("at must be HH:mm")
        return v

    @field_validator("days")
    @classmethod
    def _days(cls, v: str) -> str:
        if not _DAYS_RE.match(v):
            raise ValueError("days must be daily|weekdays|weekends or a list like mon,tue")
        return v

    def weekdays(self) -> set[int]:
        if self.days == "daily":
            return set(range(7))
        if self.days == "weekdays":
            return set(range(5))
        if self.days == "weekends":
            return {5, 6}
        return {_DAY_NAMES.index(d) for d in self.days.split(",")}

    def hour_minute(self) -> tuple[int, int]:
        h, m = self.at.split(":")
        return int(h), int(m)


class Meta(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)

    schema_id: Literal["agent/1"] = Field(alias="schema")
    name: str = Field(pattern=SLUG.pattern)
    version: int = Field(ge=1)
    display_name: str = Field(min_length=1, max_length=40)
    role: Literal["orchestrator", "subagent"]
    description: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    model_hint: Literal["local", "cloud", "auto"]
    tool_profile: Literal["orchestrator", "reader", "writer"]
    max_iterations: int = Field(default=5, ge=1, le=10)
    tts_voice: str | None = Field(default=None, min_length=1)
    greeting: str | None = Field(default=None, max_length=80)
    schedules: list[Schedule] | None = None

    @model_validator(mode="after")
    def _role_rules(self) -> Self:
        if self.role == "orchestrator":
            if self.tool_profile != "orchestrator":
                raise ValueError("orchestrator needs tool_profile: orchestrator")
            if self.model_hint not in ("local", "cloud"):
                raise ValueError("orchestrator model_hint must be local or cloud")
            if self.schedules is not None:
                raise ValueError("schedules are for subagents only")
        else:
            if self.tool_profile not in ("reader", "writer"):
                raise ValueError("subagent tool_profile must be reader or writer")
            if self.tts_voice is not None or self.greeting is not None:
                raise ValueError("tts_voice and greeting are for the orchestrator only")
        ids = [s.id for s in self.schedules or []]
        if len(ids) != len(set(ids)):
            raise ValueError("schedule ids must be unique")
        return self


@dataclass(frozen=True)
class Agent:
    meta: Meta
    body: str
    voice_brief: str
    path: Path

    @property
    def name(self) -> str:
        return self.meta.name


@dataclass
class AgentResult:
    dirname: str
    agent: Agent | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped: str | None = None


@dataclass
class Snapshot:
    results: list[AgentResult]
    errors: list[str]
    warnings: list[str]
    agents: dict[str, Agent]
    orchestrator: Agent | None

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def invalid(self) -> list[str]:
        return [r.dirname for r in self.results if r.errors]

    def roster(self) -> list[Agent]:
        return sorted(
            (a for a in self.agents.values() if a.meta.enabled and a.meta.role == "subagent"),
            key=lambda a: a.name,
        )

    def resolve(self, name: str) -> Agent | None:
        """Forgiving lookup: ``orchestrator``, a casefolded slug, or a display name."""
        key = name.strip().casefold()
        key = key.removeprefix("the ").strip()
        if key == "orchestrator":
            return self.orchestrator
        if key in self.agents:
            return self.agents[key]
        for agent in self.agents.values():
            if agent.meta.display_name.casefold() == key:
                return agent
        return None


def split_frontmatter(text: str) -> tuple[str, str] | None:
    """Return (frontmatter, rest) or None when the file has no frontmatter block."""
    m = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", text, re.DOTALL)
    return (m.group(1), m.group(2)) if m else None


def split_body(rest: str) -> tuple[str, str]:
    """Split the markdown after the frontmatter into (instructions, voice brief)."""
    m = re.search(r"^##[ \t]+voice brief[ \t]*$", rest, re.IGNORECASE | re.MULTILINE)
    if not m:
        return rest.strip(), ""
    body = rest[: m.start()].strip()
    after = rest[m.end() :]
    nxt = re.search(r"^##[ \t]+\S", after, re.MULTILINE)
    return body, (after[: nxt.start()] if nxt else after).strip()


def _fmt_validation(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "frontmatter"
        out.append(f"{loc}: {e['msg']}")
    return out


def parse_agent(dirname: str, folder: Path) -> AgentResult:
    res = AgentResult(dirname)
    if not SLUG.match(dirname):
        res.errors.append(f"folder name '{dirname}' must match ^[a-z][a-z0-9-]{{1,31}}$")
    agent_md = folder / "agent.md"
    if not agent_md.is_file():
        res.errors.append("agent.md is missing")
        return res
    text = agent_md.read_text(encoding="utf-8", errors="replace")
    parts = split_frontmatter(text)
    if parts is None:
        res.errors.append("agent.md has no frontmatter block")
        return res
    try:
        data = yaml.safe_load(parts[0])
    except yaml.YAMLError as exc:
        res.errors.append(f"frontmatter is not valid YAML: {exc}")
        return res
    if not isinstance(data, dict):
        res.errors.append("frontmatter must be a mapping")
        return res
    schema = data.get("schema")
    if isinstance(schema, str) and schema.startswith("agent/") and schema != "agent/1":
        res.skipped = f"unknown schema major '{schema}'"
        return res
    try:
        meta = Meta.model_validate(data)
    except ValidationError as exc:
        res.errors.extend(_fmt_validation(exc))
        return res
    if meta.name != dirname:
        res.errors.append(f"name '{meta.name}' must equal the folder name '{dirname}'")
    body, brief = split_body(parts[1])
    if meta.role == "orchestrator":
        if not brief:
            res.errors.append("orchestrator needs a non-empty '## voice brief' section")
        elif est_tokens(brief) > VOICE_BRIEF_MAX_TOKENS:
            res.errors.append(
                f"voice brief is ~{est_tokens(brief)} tokens (max {VOICE_BRIEF_MAX_TOKENS})"
            )
    else:
        tokens = est_tokens(body)
        if meta.model_hint in ("local", "auto") and tokens > LOCAL_BODY_MAX_TOKENS:
            res.errors.append(f"body is ~{tokens} tokens (max {LOCAL_BODY_MAX_TOKENS})")
        elif meta.model_hint == "cloud":
            if tokens > CLOUD_BODY_WARN_TOKENS:
                res.warnings.append(f"body is ~{tokens} tokens (soft max {CLOUD_BODY_WARN_TOKENS})")
            elif tokens > LOCAL_BODY_MAX_TOKENS:
                res.warnings.append(
                    f"body is ~{tokens} tokens; the local fallback truncates it to "
                    f"{LOCAL_BODY_MAX_TOKENS}"
                )
    if not (folder / "index.md").is_file():
        res.errors.append("index.md is missing")
    if not res.errors:
        res.agent = Agent(meta=meta, body=body, voice_brief=brief, path=agent_md)
    return res


class AgentRegistry:
    """Loads ``machine/agents/`` and caches each definition by file mtime."""

    def __init__(self, agents_dir: Path) -> None:
        self.agents_dir = agents_dir
        self._cache: dict[str, tuple[tuple[int, int, bool], AgentResult]] = {}

    def snapshot(self) -> Snapshot:
        results: list[AgentResult] = []
        errors: list[str] = []
        warnings: list[str] = []
        if not self.agents_dir.is_dir():
            errors.append(f"{self.agents_dir} does not exist")
            return Snapshot([], errors, warnings, {}, None)
        entries = sorted(
            (e for e in os.scandir(self.agents_dir) if e.is_dir()), key=lambda e: e.name
        )
        for entry in entries:
            results.append(self._load(entry.name, Path(entry.path)))
        groups: dict[str, list[AgentResult]] = {}
        for r in results:
            groups.setdefault(r.dirname.casefold(), []).append(r)
        for group in groups.values():
            if len(group) > 1:
                names = ", ".join(r.dirname for r in group)
                for r in group:
                    r.errors.append(f"case-insensitive duplicate folder names: {names}")
                    r.agent = None
        agents = {r.agent.name: r.agent for r in results if r.agent and not r.errors}
        enabled_orch = [
            a for a in agents.values() if a.meta.role == "orchestrator" and a.meta.enabled
        ]
        orchestrator = enabled_orch[0] if len(enabled_orch) == 1 else None
        for r in results:
            errors.extend(f"{r.dirname}: {e}" for e in r.errors)
            warnings.extend(f"{r.dirname}: {w}" for w in r.warnings)
            if r.skipped:
                warnings.append(f"{r.dirname}: skipped, {r.skipped}")
        if len(enabled_orch) != 1:
            errors.append(f"expected exactly one enabled orchestrator, found {len(enabled_orch)}")
        return Snapshot(results, errors, warnings, agents, orchestrator)

    def _load(self, dirname: str, folder: Path) -> AgentResult:
        md = folder / "agent.md"
        try:
            st = md.stat()
            key = (st.st_mtime_ns, st.st_size, (folder / "index.md").is_file())
        except OSError:
            key = (0, 0, (folder / "index.md").is_file())
        cached = self._cache.get(dirname)
        if cached and cached[0] == key:
            res = cached[1]
            return AgentResult(
                res.dirname, res.agent, list(res.errors), list(res.warnings), res.skipped
            )
        res = parse_agent(dirname, folder)
        self._cache[dirname] = (key, res)
        return AgentResult(
            res.dirname, res.agent, list(res.errors), list(res.warnings), res.skipped
        )
