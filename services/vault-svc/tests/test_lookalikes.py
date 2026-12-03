"""Look-alikes of ASCII letters are refused in path components; real accents are not."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import sol

LOOKALIKES = [
    "personal/ſtandup.md",
    "personal/meetıngs/x.md",
    "machine/agents/ſol/index.md",
    "machine/shared/uſer.md",
]


def tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


@pytest.mark.parametrize("path", LOOKALIKES)
def test_lookalike_paths_are_refused_on_read_and_write(client: TestClient, path: str) -> None:
    r = client.post("/tools/read_note", headers=sol(), json={"path": path})
    assert r.status_code == 422, r.text
    w = client.post("/tools/write_note", headers=sol(), json={"path": path, "text": "hello"})
    assert w.status_code == 422, w.text


@pytest.mark.parametrize("path", LOOKALIKES)
def test_refused_write_creates_nothing_on_disk(
    client: TestClient, vault_root: Path, path: str
) -> None:
    before = tree(vault_root)
    w = client.post("/tools/write_note", headers=sol(), json={"path": path, "text": "hello"})
    assert w.status_code == 422
    assert tree(vault_root) == before


@pytest.mark.parametrize("path", ["personal/café.md", "personal/über.md"])
def test_genuine_accents_are_accepted(client: TestClient, vault_root: Path, path: str) -> None:
    w = client.post("/tools/write_note", headers=sol(), json={"path": path, "text": "hello"})
    assert w.status_code == 200, w.text
    assert (vault_root / path).is_file()
    r = client.post("/tools/read_note", headers=sol(), json={"path": path})
    assert r.status_code == 200, r.text
