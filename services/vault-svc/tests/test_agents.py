import shutil
from pathlib import Path

import pytest

from vault_svc.__main__ import main
from vault_svc.agents import AgentRegistry

SOL_MD = """---
schema: agent/1
name: {name}
version: 1
display_name: Sol
role: orchestrator
description: An orchestrator
model_hint: local
tool_profile: orchestrator
{extra}---
# instructions
Body.
{brief}"""


def registry(vault_root: Path) -> AgentRegistry:
    return AgentRegistry(vault_root / "machine" / "agents")


def errors_for(vault_root: Path) -> list[str]:
    return registry(vault_root).snapshot().errors


def write_agent(vault_root: Path, folder: str, text: str, index: bool = True) -> Path:
    d = vault_root / "machine/agents" / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "agent.md").write_text(text)
    if index:
        (d / "index.md").write_text("# index\n")
    return d


def test_seeds_are_valid(vault_root: Path) -> None:
    snap = registry(vault_root).snapshot()
    assert snap.ok, snap.errors
    assert snap.orchestrator is not None and snap.orchestrator.name == "sol"
    assert sorted(snap.agents) == ["kit", "scout", "scribe", "sol"]
    scribe = snap.agents["scribe"].meta
    assert [s.id for s in scribe.schedules or []] == ["inbox-digest", "evening-wrap"]
    assert [a.name for a in snap.roster()] == ["kit", "scout", "scribe"]


def test_rejects_titlecase_dirent(vault_root: Path) -> None:
    sol = vault_root / "machine/agents/sol"
    sol.rename(vault_root / "machine/agents/tmp")
    (vault_root / "machine/agents/tmp").rename(vault_root / "machine/agents/Sol")
    errs = errors_for(vault_root)
    assert any("Sol" in e and "folder name" in e for e in errs)
    assert registry(vault_root).snapshot().orchestrator is None


def test_rejects_two_orchestrators(vault_root: Path) -> None:
    shutil.copytree(vault_root / "machine/agents/sol", vault_root / "machine/agents/sol2")
    text = (
        (vault_root / "machine/agents/sol2/agent.md").read_text().replace("name: sol", "name: sol2")
    )
    (vault_root / "machine/agents/sol2/agent.md").write_text(text)
    snap = registry(vault_root).snapshot()
    assert any("exactly one enabled orchestrator, found 2" in e for e in snap.errors)
    assert snap.orchestrator is None


def test_rejects_orchestrator_without_voice_brief(vault_root: Path) -> None:
    write_agent(vault_root, "sol", SOL_MD.format(name="sol", extra="", brief=""))
    assert any("voice brief" in e for e in errors_for(vault_root))


def test_rejects_voice_brief_over_400_tokens(vault_root: Path) -> None:
    brief = "## voice brief\n" + "word " * 330  # 1650 chars, about 412 tokens
    write_agent(vault_root, "sol", SOL_MD.format(name="sol", extra="", brief=brief))
    assert any("voice brief is ~" in e and "max 400" in e for e in errors_for(vault_root))
    ok = "## voice brief\n" + "word " * 300  # 1500 chars, 375 tokens
    write_agent(vault_root, "sol", SOL_MD.format(name="sol", extra="", brief=ok))
    assert errors_for(vault_root) == []


def test_rejects_subagent_with_tts_voice(vault_root: Path) -> None:
    path = vault_root / "machine/agents/scout/agent.md"
    path.write_text(
        path.read_text().replace("max_iterations: 8", "max_iterations: 8\ntts_voice: af_heart")
    )
    assert any("scout" in e and "tts_voice" in e for e in errors_for(vault_root))
    assert "scout" not in registry(vault_root).snapshot().agents  # skipped, not half-loaded


def test_rejects_unknown_model_hint(vault_root: Path) -> None:
    path = vault_root / "machine/agents/scout/agent.md"
    path.write_text(path.read_text().replace("model_hint: auto", "model_hint: gpu"))
    assert any("scout" in e and "model_hint" in e for e in errors_for(vault_root))


@pytest.mark.parametrize(
    ("old", "new", "needle"),
    [
        ("name: scout", "name: scoot", "must equal the folder name"),
        ("tool_profile: reader", "tool_profile: orchestrator", "tool_profile"),
        ("version: 1", "version: 0", "version"),
        ("max_iterations: 8", "max_iterations: 99", "max_iterations"),
    ],
)
def test_other_frontmatter_rejections(vault_root: Path, old: str, new: str, needle: str) -> None:
    path = vault_root / "machine/agents/scout/agent.md"
    path.write_text(path.read_text().replace(old, new))
    assert any("scout" in e and needle in e for e in errors_for(vault_root))


def test_schedule_rules(vault_root: Path) -> None:
    path = vault_root / "machine/agents/scribe/agent.md"
    text = path.read_text()
    path.write_text(text.replace('at: "21:00"', 'at: "25:00"'))
    assert any("scribe" in e and "HH:mm" in e for e in errors_for(vault_root))
    path.write_text(text.replace("id: evening-wrap", "id: inbox-digest"))
    assert any("unique" in e for e in errors_for(vault_root))
    path.write_text(text.replace("days: daily", "days: someday", 1))
    assert any("days" in e for e in errors_for(vault_root))


def test_schedules_on_orchestrator_rejected(vault_root: Path) -> None:
    extra = 'schedules:\n  - {id: x1, at: "09:00", days: daily, task: t}\n'
    write_agent(
        vault_root, "sol", SOL_MD.format(name="sol", extra=extra, brief="## voice brief\nhi")
    )
    assert any("subagents only" in e for e in errors_for(vault_root))


def test_missing_index_and_agent_md(vault_root: Path) -> None:
    (vault_root / "machine/agents/scout/index.md").unlink()
    assert any("scout" in e and "index.md" in e for e in errors_for(vault_root))
    (vault_root / "machine/agents/kit/agent.md").unlink()
    assert any("kit" in e and "agent.md is missing" in e for e in errors_for(vault_root))


def test_unknown_schema_major_is_skipped_not_an_error(vault_root: Path) -> None:
    path = vault_root / "machine/agents/scout/agent.md"
    path.write_text(path.read_text().replace("agent/1", "agent/2"))
    snap = registry(vault_root).snapshot()
    assert snap.ok
    assert any("scout" in w and "unknown schema" in w for w in snap.warnings)
    assert "scout" not in snap.agents


def test_case_insensitive_duplicates_rejected(vault_root: Path) -> None:
    shutil.copytree(vault_root / "machine/agents/scout", vault_root / "machine/agents/Scout")
    assert any("duplicate" in e for e in errors_for(vault_root))


def test_cache_follows_mtime(vault_root: Path) -> None:
    reg = registry(vault_root)
    assert reg.snapshot().agents["scout"].meta.version == 1
    path = vault_root / "machine/agents/scout/agent.md"
    path.write_text(path.read_text().replace("version: 1", "version: 2"))
    assert reg.snapshot().agents["scout"].meta.version == 2


def test_forgiving_resolve(vault_root: Path) -> None:
    snap = registry(vault_root).snapshot()
    assert snap.resolve("Scribe") is snap.agents["scribe"]
    assert snap.resolve("the scribe") is snap.agents["scribe"]
    assert snap.resolve("orchestrator") is snap.agents["sol"]
    assert snap.resolve("nobody") is None


def test_cli_validate(vault_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "--vault", str(vault_root)]) == 0
    assert "OK" in capsys.readouterr().out
    (vault_root / "machine/agents/scout/index.md").unlink()
    assert main(["validate", "--vault", str(vault_root)]) == 1
    assert main(["validate", "--vault", str(vault_root / "nope")]) == 2
