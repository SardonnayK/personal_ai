import os
from pathlib import Path

import pytest

from voice_agent.vault import MAX_READ_CHARS, Vault, VaultError


# -- confinement: reads --------------------------------------------------------------
@pytest.mark.parametrize(
    "bad",
    [
        "../secret.md",
        "Projects/../../secret.md",
        "..\\secret.md",
        "Projects/..\\..\\secret.md",
        "/etc/passwd.md",
        "C:\\Windows\\x.md",
        "\\\\server\\share\\x.md",
        "",
        "   ",
        "bad\x00.md",
    ],
)
def test_read_rejects_traversal_absolute_and_junk(vault: Vault, bad: str) -> None:
    with pytest.raises(VaultError):
        vault.read(bad)


def test_read_rejects_absolute_path_even_inside_vault(vault: Vault, vault_root: Path) -> None:
    with pytest.raises(VaultError, match="Absolute"):
        vault.read(str(vault_root / "Ideas.md"))


def test_read_rejects_non_markdown(vault: Vault) -> None:
    with pytest.raises(VaultError, match=r"\.md"):
        vault.read("Projects/data.txt")


def test_read_rejects_symlink_file_escape(vault: Vault, vault_root: Path) -> None:
    (vault_root / "link.md").symlink_to(vault_root.parent / "secret.md")
    with pytest.raises(VaultError, match="escapes"):
        vault.read("link.md")


def test_read_rejects_symlink_dir_escape(vault: Vault, vault_root: Path) -> None:
    (vault_root / "outside").symlink_to(vault_root.parent, target_is_directory=True)
    with pytest.raises(VaultError, match="escapes"):
        vault.read("outside/secret.md")
    with pytest.raises(VaultError, match="escapes"):
        vault.list("outside")


def test_symlink_inside_vault_is_allowed(vault: Vault, vault_root: Path) -> None:
    (vault_root / "alias.md").symlink_to(vault_root / "Ideas.md")
    assert "gardening" in vault.read("alias.md")


# -- confinement: writes -------------------------------------------------------------
@pytest.mark.parametrize(
    "bad",
    ["../secret2.md", "AI Inbox/../../secret2.md", "/tmp/x.md", "AI Inbox/../Ideas.md"],
)
def test_write_rejects_traversal_and_absolute(vault: Vault, bad: str) -> None:
    with pytest.raises(VaultError):
        vault.create(bad, "x")
    with pytest.raises(VaultError):
        vault.append(bad, "x")


def test_write_rejects_non_markdown(vault: Vault) -> None:
    with pytest.raises(VaultError, match=r"\.md"):
        vault.create("AI Inbox/x.txt", "x")


def test_write_rejects_symlink_escape_inside_inbox(vault: Vault, vault_root: Path) -> None:
    outside = vault_root.parent / "outdir"
    outside.mkdir()
    (vault_root / "AI Inbox" / "esc").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError, match="escapes"):
        vault.create("AI Inbox/esc/new.md", "x")
    assert not (outside / "new.md").exists()


def test_append_rejects_symlink_file_escape(vault: Vault, vault_root: Path) -> None:
    target = vault_root.parent / "secret.md"
    (vault_root / "AI Inbox" / "evil.md").symlink_to(target)
    before = target.read_text()
    with pytest.raises(VaultError, match="escapes"):
        vault.append("AI Inbox/evil.md", "pwned")
    assert target.read_text() == before


def test_write_rejects_dangling_symlink_escape(vault: Vault, vault_root: Path) -> None:
    target = vault_root.parent / "not-yet.md"
    (vault_root / "AI Inbox" / "dangling.md").symlink_to(target)
    with pytest.raises(VaultError):
        vault.create("AI Inbox/dangling.md", "x")
    assert not target.exists()


def test_write_subdir_symlinked_outside_vault_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "v"
    root.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (root / "AI Inbox").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError):
        Vault(root, "AI Inbox").create("AI Inbox/x.md", "x")
    assert not (outside / "x.md").exists()


# -- write-subdir rule and read-only -------------------------------------------------
def test_create_in_write_subdir(vault: Vault, vault_root: Path) -> None:
    assert vault.create("AI Inbox/sub/New.md", "hello") == "AI Inbox/sub/New.md"
    assert (vault_root / "AI Inbox" / "sub" / "New.md").read_text() == "hello\n"


def test_create_refuses_existing(vault: Vault) -> None:
    with pytest.raises(VaultError, match="already exists"):
        vault.create("AI Inbox/Existing.md", "x")


@pytest.mark.parametrize("path", ["Ideas.md", "Projects/New.md", "AI Inbox2/x.md"])
def test_writes_outside_write_subdir_refused(vault: Vault, vault_root: Path, path: str) -> None:
    with pytest.raises(VaultError, match="only allowed under"):
        vault.create(path, "x")
    (vault_root / "AI Inbox2").mkdir(exist_ok=True)
    with pytest.raises(VaultError, match="only allowed under"):
        vault.append(path, "x")
    assert "Compost" in vault.read("Ideas.md") and not (vault_root / "Projects/New.md").exists()


def test_append_adds_newline_separation(vault: Vault, vault_root: Path) -> None:
    vault.append("AI Inbox/Existing.md", "second")
    assert (vault_root / "AI Inbox" / "Existing.md").read_text() == "first line\nsecond\n"


def test_append_requires_existing_note(vault: Vault) -> None:
    with pytest.raises(VaultError, match="create_note"):
        vault.append("AI Inbox/Missing.md", "x")


def test_empty_and_oversized_text_refused(vault: Vault) -> None:
    with pytest.raises(VaultError):
        vault.create("AI Inbox/e.md", "  ")
    with pytest.raises(VaultError, match="too long"):
        vault.create("AI Inbox/big.md", "x" * 30_000)


def test_read_only_refuses_all_writes_but_allows_reads(vault_root: Path) -> None:
    ro = Vault(vault_root, "AI Inbox", read_only=True)
    with pytest.raises(VaultError, match="read-only"):
        ro.create("AI Inbox/New.md", "x")
    with pytest.raises(VaultError, match="read-only"):
        ro.append("AI Inbox/Existing.md", "x")
    assert not (vault_root / "AI Inbox" / "New.md").exists()
    assert ro.read("AI Inbox/Existing.md") == "first line"


def test_custom_write_subdir(vault_root: Path) -> None:
    v = Vault(vault_root, "Scratch")
    v.create("Scratch/a.md", "x")
    with pytest.raises(VaultError):
        v.create("AI Inbox/a.md", "x")


# -- search / read / list ------------------------------------------------------------
def test_search_is_case_insensitive_over_content_with_snippet(vault: Vault) -> None:
    hits = vault.search("oxidizer")
    assert [h.path for h in hits] == ["Projects/Rocket.md"]
    assert "OXIDIZER ratio" in hits[0].snippet


def test_search_matches_filename_and_ranks_it_first(vault: Vault, vault_root: Path) -> None:
    (vault_root / "Oxidizer plan.md").write_text("nothing relevant")
    hits = vault.search("OXIDIZER")
    assert hits[0].path == "Oxidizer plan.md"
    assert {h.path for h in hits} == {"Oxidizer plan.md", "Projects/Rocket.md"}


def test_search_skips_hidden_nonmd_and_outside_files(vault: Vault, vault_root: Path) -> None:
    (vault_root / "link.md").symlink_to(vault_root.parent / "secret.md")
    paths = {h.path for h in vault.search("oxidizer")}
    assert paths == {"Projects/Rocket.md"}


def test_search_limit_and_empty_query(vault: Vault, vault_root: Path) -> None:
    for i in range(10):
        (vault_root / f"n{i}.md").write_text("needle")
    assert len(vault.search("needle", limit=3)) == 3
    with pytest.raises(VaultError):
        vault.search("  ")


def test_read_truncates_long_notes(vault: Vault, vault_root: Path) -> None:
    (vault_root / "long.md").write_text("a" * (MAX_READ_CHARS + 500))
    text = vault.read("long.md")
    assert text.startswith("a" * MAX_READ_CHARS)
    assert "truncated" in text and len(text) < MAX_READ_CHARS + 100


def test_read_missing_note(vault: Vault) -> None:
    with pytest.raises(VaultError, match="not found"):
        vault.read("Nope.md")


def test_list_top_level_and_folder(vault: Vault) -> None:
    assert vault.list("") == ["AI Inbox/", "Ideas.md", "Projects/"]
    assert vault.list("Projects") == ["Projects/Rocket.md"]
    with pytest.raises(VaultError, match="not found"):
        vault.list("Nope")


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_list_hides_symlinks_leaving_vault(vault: Vault, vault_root: Path) -> None:
    (vault_root / "link.md").symlink_to(vault_root.parent / "secret.md")
    assert "link.md" not in vault.list("")
