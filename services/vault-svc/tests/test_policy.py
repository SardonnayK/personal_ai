"""Confinement and zone policy, unit level (descends from voice-agent tests/test_vault.py)."""

from pathlib import Path

import pytest

from vault_svc.policy import Actor, Vault, VaultError, ZonePolicy, is_named

SOL = Actor("sol", "orchestrator", "orchestrator")
SCRIBE = Actor("scribe", "subagent", "writer")
SCOUT = Actor("scout", "subagent", "reader")


@pytest.fixture
def vault(vault_root: Path) -> Vault:
    return Vault(vault_root)


@pytest.fixture
def policy(vault: Vault) -> ZonePolicy:
    return ZonePolicy(vault)


# -- confinement ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad",
    [
        "../secret.md",
        "personal/../../secret.md",
        "personal\\..\\..\\secret.md",
        "/etc/passwd.md",
        "C:\\Windows\\x.md",
        "\\\\server\\share\\x.md",
        "",
        "   ",
        "bad\x00.md",
        "personal~1inbox~1x.md",
        "personal/inbox~1x.md",
        "personal/~/x.md",
        "personal/.hidden/x.md",
        "notes.md",  # not under a zone
        ".obsidian/x.md",
        "Personal/x.md",  # zones are lowercase
        "personal/data.txt",
    ],
)
def test_read_rejects_bad_paths(vault: Vault, bad: str) -> None:
    with pytest.raises(VaultError) as exc:
        vault.read(bad)
    assert exc.value.code == "invalid_request"


def test_read_rejects_symlink_escape(vault: Vault, vault_root: Path) -> None:
    (vault_root.parent / "secret.md").write_text("TOP SECRET")
    (vault_root / "personal/link.md").symlink_to(vault_root.parent / "secret.md")
    with pytest.raises(VaultError, match="escapes"):
        vault.read("personal/link.md")
    (vault_root / "personal/outside").symlink_to(vault_root.parent, target_is_directory=True)
    with pytest.raises(VaultError, match="escapes"):
        vault.read("personal/outside/secret.md")
    with pytest.raises(VaultError, match="escapes"):
        vault.list("personal/outside")


def test_create_refuses_symlink_escapes(vault: Vault, vault_root: Path) -> None:
    outside = vault_root.parent / "outdir"
    outside.mkdir()
    (vault_root / "personal/inbox/esc").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError, match="escapes"):
        vault.create("personal/inbox/esc/new.md", "x")
    (vault_root / "personal/inbox/dangling.md").symlink_to(vault_root.parent / "not-yet.md")
    with pytest.raises(VaultError):
        vault.create("personal/inbox/dangling.md", "x")
    assert not (outside / "new.md").exists() and not (vault_root.parent / "not-yet.md").exists()


def test_read_truncates_and_list_skips_hidden(vault: Vault, vault_root: Path) -> None:
    (vault_root / "personal/long.md").write_text("a" * 5000)
    text, truncated = vault.read("personal/long.md", 4000)
    assert len(text) == 4000 and truncated
    (vault_root / "personal/.secret").mkdir()
    assert vault.list("") == ["personal/", "project/", "machine/"]
    assert not any(".secret" in e for e in vault.list("personal"))


# -- protected paths: denied for every writer, in every spelling ------------------------------
@pytest.mark.parametrize(
    "path",
    [
        "machine/agents/sol/agent.md",
        "machine/agents/sol/memory.md",
        "machine/agents/sol/memory.prev.md",
        "machine/agents/sol/log/2026-12-02.md",
        "machine/agents/SOL/MEMORY.md",
        "machine/agents/sol/notes/agent.md",
        "machine/agents/scribe/journal/2026-12-02.md",  # other agent's folder
        "machine/agents/scribe/index.md",
        "machine/agents/sol/random.md",  # not an allowed spot in an own folder
        "machine/shared/user.md",
        "machine/shared/USER.md",
        "machine/readme.md",
        "machine/agents/newagent.md",
    ],
)
def test_orchestrator_protected_paths_denied(policy: ZonePolicy, path: str) -> None:
    with pytest.raises(VaultError) as exc:
        policy.decide(SOL, path, "append")
    assert exc.value.code == "write_forbidden"


@pytest.mark.parametrize(
    "path",
    [
        "machine/agents/scribe/agent.md",
        "machine/agents/scribe/memory.md",
        "machine/agents/scribe/log/x.md",
        "machine/agents/sol/notes/x.md",
        "machine/agents/scout/index.md",
        "machine/shared/user.md",
    ],
)
def test_subagent_protected_paths_denied(policy: ZonePolicy, path: str) -> None:
    with pytest.raises(VaultError) as exc:
        policy.decide(SCRIBE, path, "append")
    assert exc.value.code == "write_forbidden"


@pytest.mark.parametrize(
    "path",
    ["../x.md", "personal/inbox/../../x.md", "personal~1inbox~1x.md", "x.md", "personal/.a/x.md"],
)
def test_writes_reject_traversal_and_junk(policy: ZonePolicy, path: str) -> None:
    with pytest.raises(VaultError):
        policy.decide(SOL, path, "append")


def test_reader_cannot_write(policy: ZonePolicy) -> None:
    with pytest.raises(VaultError) as exc:
        policy.decide(SCOUT, "personal/inbox/x.md", "append")
    assert exc.value.code == "write_forbidden"


def test_own_folder_is_writable(policy: ZonePolicy) -> None:
    d = policy.decide(SCRIBE, "machine/agents/scribe/journal/2026-12-02.md", "append")
    assert d.action == "create"
    assert policy.decide(SCRIBE, "machine/agents/scribe/index.md", "replace").action == "replace"
    assert (
        policy.decide(SCRIBE, "machine/agents/scribe/agent.proposed.md", "append").action
        == "create"
    )


# -- zone rules ----------------------------------------------------------------------------
def test_new_note_rules(policy: ZonePolicy) -> None:
    assert policy.decide(SOL, "personal/meetings/new.md", "append").action == "create"
    assert policy.decide(SCRIBE, "personal/inbox/new.md", "append").action == "create"
    assert policy.decide(SCRIBE, "project/acme/new.md", "append").action == "create"
    with pytest.raises(VaultError, match="personal/inbox only"):
        policy.decide(SCRIBE, "personal/meetings/new.md", "append")
    with pytest.raises(VaultError, match="log_today"):
        policy.decide(SOL, "personal/daily/2026-12-02.md", "append")


def test_existing_human_note_rules(policy: ZonePolicy) -> None:
    assert policy.decide(SOL, "personal/meetings/x.md", "append").action == "confirm"
    assert policy.decide(SOL, "personal/meetings/x.md", "append", confirmed=True).action == "append"
    with pytest.raises(VaultError) as exc:
        policy.decide(SOL, "personal/meetings/x.md", "replace")
    assert exc.value.code == "write_forbidden"
    with pytest.raises(VaultError) as exc:
        policy.decide(SCRIBE, "personal/meetings/x.md", "append")
    assert exc.value.code == "write_not_granted"
    with pytest.raises(VaultError) as exc:
        policy.decide(SCRIBE, "project/_patterns/readme.md", "append")
    assert exc.value.code == "write_not_granted"


def test_agent_authored_notes_are_appendable_by_their_author(
    policy: ZonePolicy, vault_root: Path
) -> None:
    (vault_root / "project/_patterns/mine.md").write_text("---\nagent: scribe\n---\ntext\n")
    assert policy.decide(SCRIBE, "project/_patterns/mine.md", "append").action == "append"
    with pytest.raises(VaultError):
        policy.decide(SCRIBE, "project/_patterns/mine.md", "replace")
    assert policy.decide(SOL, "project/_patterns/mine.md", "append").action == "confirm"


def test_is_named() -> None:
    p = "personal/meetings/standup-notes.md"
    assert is_named(p, "please fix personal/meetings/standup-notes.md")
    assert is_named(p, "edit personal/meetings/standup-notes please")
    assert is_named(p, "append to [[Standup-Notes]]")
    assert is_named(p, "update the standup-notes note", bare_ok=True)
    assert not is_named(p, "update the standup-notes note")
    assert not is_named(p, "update my standup")
    assert not is_named(p, "update standup-notes-2")


def test_affirmation_and_negation() -> None:
    from vault_svc.tools import is_affirmative

    for yes in ("ok", "okay.", "Okay!", "yes", "ok, sure"):
        assert is_affirmative(yes), yes
    for no in ("yes but wait", "yes, don't", "no", "yes, no problem", "ok but wait"):
        assert not is_affirmative(no), no
