from pathlib import Path

import pytest

from voice_agent.vault import Vault


@pytest.fixture
def vault_root(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    (root / "AI Inbox").mkdir(parents=True)
    (root / "Projects").mkdir()
    (root / ".obsidian").mkdir()
    (root / "Ideas.md").write_text("Notes about gardening and the Compost heap.\n")
    (root / "Projects" / "Rocket.md").write_text("Engine design. Remember the OXIDIZER ratio.\n")
    (root / "Projects" / "data.txt").write_text("oxidizer in a txt file")
    (root / ".obsidian" / "hidden.md").write_text("oxidizer in hidden dir")
    (root / "AI Inbox" / "Existing.md").write_text("first line")
    (tmp_path / "secret.md").write_text("TOP SECRET oxidizer")
    return root


@pytest.fixture
def vault(vault_root: Path) -> Vault:
    return Vault(vault_root, "AI Inbox", read_only=False)
