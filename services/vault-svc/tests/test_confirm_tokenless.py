"""confirm_write without a token uses the session's one pending confirmation."""

from pathlib import Path

from fastapi.testclient import TestClient

from conftest import say, sol

X = "personal/meetings/x.md"


def write(client: TestClient, text: str, **hdr: str):
    return client.post("/tools/write_note", headers=sol(**hdr), json={"path": X, "text": text})


def confirm(client: TestClient, body: dict | None = None, **hdr: str):
    return client.post("/tools/confirm_write", headers=sol(**hdr), json=body or {})


def content(root: Path) -> str:
    return (root / X).read_text()


def test_tokenless_confirm_writes_after_a_yes(client: TestClient, vault_root: Path) -> None:
    say(client, "edit x")
    assert write(client, "added line").json()["status"] == "needs_confirmation"
    say(client, "yes")
    assert confirm(client).status_code == 200
    assert "added line" in content(vault_root)


def test_empty_token_is_the_same_as_missing(client: TestClient, vault_root: Path) -> None:
    say(client, "edit x")
    write(client, "added line")
    say(client, "yes")
    assert confirm(client, {"token": ""}).status_code == 200
    assert "added line" in content(vault_root)


def test_tokenless_confirm_after_a_no_fails_and_later_yes_does_not_write(
    client: TestClient, vault_root: Path
) -> None:
    say(client, "edit x")
    write(client, "added line")
    say(client, "no")
    assert confirm(client).status_code == 409
    say(client, "yes")
    assert confirm(client).status_code == 404
    assert "added line" not in content(vault_root)


def test_tokenless_confirm_before_any_answer_fails(client: TestClient, vault_root: Path) -> None:
    say(client, "edit x")
    write(client, "added line")
    assert confirm(client).status_code == 409
    assert "added line" not in content(vault_root)


def test_tokenless_confirm_with_nothing_pending_fails_cleanly(client: TestClient) -> None:
    say(client, "yes")
    r = confirm(client)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_tokenless_confirm_ignores_another_sessions_confirmation(
    client: TestClient, vault_root: Path
) -> None:
    say(client, "edit x", "chat:1")
    write(client, "added line")  # pending in chat:1
    say(client, "yes", "chat:2")
    r = confirm(client, **{"X-Session": "chat:2"})
    assert r.status_code == 404
    assert "added line" not in content(vault_root)
    # chat:1's own confirmation is untouched
    say(client, "yes", "chat:1")
    assert confirm(client).status_code == 200
    assert "added line" in content(vault_root)


def test_tokenless_confirm_applies_only_the_latest_write(
    client: TestClient, vault_root: Path
) -> None:
    say(client, "edit x")
    first = write(client, "first line").json()["token"]
    write(client, "second line")
    say(client, "yes")
    assert confirm(client, {"token": first}).status_code == 404  # retired
    assert confirm(client).status_code == 200
    text = content(vault_root)
    assert "second line" in text and "first line" not in text
    assert confirm(client).status_code == 404  # nothing left pending


def test_explicit_token_still_works(client: TestClient, vault_root: Path) -> None:
    say(client, "edit x")
    token = write(client, "added line").json()["token"]
    say(client, "yes")
    assert confirm(client, {"token": token}).status_code == 200
    assert "added line" in content(vault_root)
