from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import CONSOLIDATE, N8N, VOICE, Clock, say, sol, subagent
from vault_svc.agents import est_tokens
from vault_svc.prompts import TOOL_SCHEMA_TOKENS
from vault_svc.tools import PROFILE_TOOLS

# -- auth, scopes, errors ------------------------------------------------------------------


def test_health_is_open_and_reports_search_backend(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "search_backend": "keyword",
        "invalid_agents": [],
        "orchestrator": "sol@1",
    }


def test_health_degraded_when_orchestrator_invalid(client: TestClient, vault_root: Path) -> None:
    (vault_root / "machine/agents/sol/index.md").unlink()
    body = client.get("/health").json()
    assert body["status"] == "degraded" and "sol" in body["invalid_agents"]
    r = client.get("/agents/orchestrator/prompt?instance=voice", headers=N8N)
    assert r.status_code == 422 and r.json()["error"]["code"] == "agent_invalid"


def test_missing_or_bad_token_is_401(client: TestClient) -> None:
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic t-n8n"}):
        r = client.get("/agents", headers=headers)
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthorized"


def test_wrong_scope_gets_403_on_memory_put(client: TestClient) -> None:
    body = {"text": "new memory", "through": "2026-12-01"}
    for headers in (VOICE, N8N):
        r = client.put("/agents/sol/memory", headers=headers, json=body)
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "forbidden_scope"
    assert client.put("/agents/sol/memory", headers=CONSOLIDATE, json=body).status_code == 200


def test_other_wrong_scopes(client: TestClient) -> None:
    assert client.get("/agents", headers=CONSOLIDATE).status_code == 403
    assert (
        client.get(
            "/schedules/due?from=2026-12-02T00:00&to=2026-12-02T01:00", headers=VOICE
        ).status_code
        == 403
    )
    assert client.post("/grants", headers=VOICE, json={}).status_code == 403
    assert client.post("/pending", headers=VOICE, json={}).status_code == 403
    assert client.get("/pending/block", headers=CONSOLIDATE).status_code == 403


def test_validation_errors_use_the_error_shape(client: TestClient) -> None:
    r = client.post("/tools/read_note", headers=sol(), json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = client.post("/tools/read_note", headers=N8N, json={"path": "personal/inbox/x.md"})
    assert r.status_code == 422 and "X-Caller-Agent" in r.json()["error"]["message"]
    r = client.post(
        "/tools/read_note",
        headers=sol(**{"X-Caller-Agent": "ghost"}),
        json={"path": "personal/x.md"},
    )
    assert r.status_code == 404 and r.json()["error"]["details"]["roster"] == [
        "kit",
        "scout",
        "scribe",
    ]


def test_voice_token_is_pinned_to_the_orchestrator(client: TestClient) -> None:
    ok = client.post("/tools/read_note", headers=VOICE, json={"path": "personal/meetings/x.md"})
    assert ok.status_code == 200 and "kiwi" in ok.json()["text"]
    bad = client.post(
        "/tools/read_note",
        headers={**VOICE, "X-Caller-Agent": "scribe"},
        json={"path": "personal/meetings/x.md"},
    )
    assert bad.status_code == 403 and bad.json()["error"]["code"] == "forbidden_scope"


# -- tools ---------------------------------------------------------------------------------


def test_tool_profiles_match_the_normative_config() -> None:
    import json

    cfg = json.loads(
        (Path(__file__).resolve().parents[3] / "config/tool-profiles.json").read_text()
    )
    for profile in ("orchestrator", "reader", "writer"):
        assert PROFILE_TOOLS[profile] == {t["name"] for t in cfg[profile]}
    data = Path(__file__).resolve().parents[1] / "src/vault_svc/data"
    repo = Path(__file__).resolve().parents[3] / "config"
    assert (data / "conventions.md").read_text() == (
        repo / "vault-rules/conventions.md"
    ).read_text()
    assert (data / "tool-profiles.json").read_text() == (repo / "tool-profiles.json").read_text()


def test_tools_are_limited_by_profile(client: TestClient) -> None:
    scout = {**N8N, "X-Caller-Agent": "scout"}
    r = client.post("/tools/write_note", headers=scout, json={"path": "x", "text": "t"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_scope"
    assert client.post("/tools/list_notes", headers=sol(), json={}).status_code == 403
    assert (
        client.post("/tools/confirm_write", headers=subagent(), json={"token": "x"}).status_code
        == 403
    )
    assert (
        client.post("/tools/list_notes", headers=scout, json={"folder": "personal"}).status_code
        == 200
    )


def test_search_and_read(client: TestClient) -> None:
    r = client.post("/tools/search_notes", headers=sol(), json={"query": "KIWI"})
    body = r.json()
    assert body["backend"] == "keyword"
    assert body["results"][0]["path"] == "personal/meetings/x.md"
    assert "kiwi" in body["results"][0]["snippet"].lower()
    r = client.post("/tools/search_notes", headers=sol(), json={"query": "kiwi", "area": "project"})
    assert r.json()["results"] == []
    assert client.post("/tools/search_notes", headers=sol(), json={"query": " "}).status_code == 422


def test_embed_backend_is_a_stub_that_falls_back_to_keyword(settings, clock: Clock) -> None:
    from dataclasses import replace

    from vault_svc.app import create_app

    app = TestClient(create_app(replace(settings, search_backend="embed"), clock))
    assert app.get("/health").json()["search_backend"] == "keyword"
    r = app.post("/tools/search_notes", headers=sol(), json={"query": "kiwi"})
    assert r.status_code == 200 and r.json()["backend"] == "keyword"
    assert r.json()["results"]


def test_read_note_cap_and_list(client: TestClient, vault_root: Path) -> None:
    (vault_root / "personal/inbox/big.md").write_text("b" * 6000)
    r = client.post("/tools/read_note", headers=sol(), json={"path": "personal/inbox/big.md"})
    assert len(r.json()["text"]) == 4000 and r.json()["truncated"] is True
    r = client.post("/tools/read_note", headers=sol(), json={"path": "personal/inbox/none.md"})
    assert r.status_code == 404
    r = client.post("/tools/list_notes", headers=subagent(), json={"folder": "personal/inbox"})
    assert "personal/inbox/big.md" in r.json()["notes"]


def test_bare_name_goes_to_inbox_with_frontmatter(client: TestClient, vault_root: Path) -> None:
    r = client.post(
        "/tools/write_note",
        headers=sol(**{"X-Session": "voice:9"}),
        json={"path": "Call Mom!", "text": "Sunday"},
    )
    assert r.json() == {"status": "created", "path": "personal/inbox/call-mom.md"}
    text = (vault_root / "personal/inbox/call-mom.md").read_text()
    assert (
        text == "---\ncreated: 2026-12-02\nsource: voice\nagent: sol\ntype: capture\n---\nSunday\n"
    )
    r = client.post(
        "/tools/write_note",
        headers=sol(),
        json={"path": "personal/inbox/call-mom.md", "text": "more"},
    )
    assert r.json()["status"] == "appended"  # agent-authored note: no confirmation


def test_log_today_formats_lines(client: TestClient, vault_root: Path, clock: Clock) -> None:
    r = client.post(
        "/tools/log_today",
        headers=sol(**{"X-Session": "voice:1"}),
        json={"text": "planned\nthe  week"},
    )
    assert r.json()["path"] == "personal/daily/2026-12-02.md"
    clock.advance(minutes=5)
    h = {**N8N, "X-Caller-Agent": "scout", "X-Job": "j-1", "X-Source": "voice"}
    assert (
        client.post(
            "/tools/log_today", headers=h, json={"text": "task → done [[personal/inbox/r.md]]"}
        ).status_code
        == 200
    )
    text = (vault_root / "personal/daily/2026-12-02.md").read_text()
    assert text.startswith("---\ndate: 2026-12-02\ntype: daily\n---\n# 2026-12-02\n\n## log\n\n")
    assert "- 10:00 · sol (voice): planned ⏎ the week\n" in text
    assert text.endswith("- 10:05 · scout (voice): task → done [[personal/inbox/r.md]] (job j-1)\n")
    voice_only = {**VOICE}
    assert (
        client.post("/tools/log_today", headers=voice_only, json={"text": "x"}).status_code == 200
    )


# -- write policy through the API -------------------------------------------------------------


def test_writer_denied_on_existing_personal_note_without_grant(
    client: TestClient, vault_root: Path
) -> None:
    before = (vault_root / "personal/meetings/x.md").read_text()
    r = client.post(
        "/tools/write_note",
        headers=subagent(),
        json={"path": "personal/meetings/x.md", "text": "edit"},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "write_not_granted"
    assert (vault_root / "personal/meetings/x.md").read_text() == before


def test_writer_succeeds_with_a_valid_grant(client: TestClient, vault_root: Path) -> None:
    turn = say(
        client, "Please add a line to personal/meetings/x.md about pricing", "voice:1", "voice"
    )
    g = client.post(
        "/grants",
        headers=N8N,
        json={
            "agent": "scribe",
            "job_id": "j-1",
            "session_id": "voice:1",
            "turn_id": turn,
            "paths": ["personal/meetings/x.md"],
        },
    )
    assert g.status_code == 201, g.text
    grant = g.json()
    assert grant["paths"] == ["personal/meetings/x.md"] and grant["job_id"] == "j-1"
    h = subagent(**{"X-Job": "j-1", "X-Session": "voice:1", "X-Grant": grant["grant_id"]})
    r = client.post(
        "/tools/write_note",
        headers=h,
        json={"path": "personal/meetings/x.md", "text": "- pricing agreed"},
    )
    assert r.json() == {"status": "appended", "path": "personal/meetings/x.md"}
    assert (vault_root / "personal/meetings/x.md").read_text().endswith("- pricing agreed\n")
    r = client.post(
        "/tools/write_note",
        headers=h,
        json={"path": "personal/meetings/x.md", "text": "NEW\n", "mode": "replace"},
    )
    assert r.json()["status"] == "replaced"
    assert (vault_root / "personal/meetings/x.md").read_text() == "NEW\n"
    # the grant covers only the listed path and only its own job
    (vault_root / "personal/meetings/y.md").write_text("other")
    r = client.post(
        "/tools/write_note", headers=h, json={"path": "personal/meetings/y.md", "text": "z"}
    )
    assert r.status_code == 403
    r = client.post(
        "/tools/write_note",
        headers=subagent(**{"X-Job": "j-2", "X-Session": "voice:1", "X-Grant": grant["grant_id"]}),
        json={"path": "personal/meetings/x.md", "text": "z"},
    )
    assert r.status_code == 403
    # revoked grants stop working; revoking twice is fine
    assert client.delete(f"/grants/{grant['grant_id']}", headers=N8N).status_code == 204
    assert client.delete(f"/grants/{grant['grant_id']}", headers=N8N).status_code == 204
    r = client.post(
        "/tools/write_note", headers=h, json={"path": "personal/meetings/x.md", "text": "z"}
    )
    assert r.status_code == 403


def test_grant_expires_after_30_minutes(client: TestClient, clock: Clock) -> None:
    turn = say(client, "edit personal/meetings/x.md please", "voice:1")
    g = client.post(
        "/grants",
        headers=N8N,
        json={
            "agent": "scribe",
            "job_id": "j",
            "session_id": "voice:1",
            "turn_id": turn,
            "paths": ["personal/meetings/x.md"],
        },
    ).json()
    h = subagent(**{"X-Job": "j", "X-Session": "voice:1", "X-Grant": g["grant_id"]})
    clock.advance(minutes=31)
    r = client.post(
        "/tools/write_note", headers=h, json={"path": "personal/meetings/x.md", "text": "z"}
    )
    assert r.status_code == 403


@pytest.mark.parametrize(
    ("agent", "session", "text", "paths"),
    [
        ("scribe", "voice:1", "edit something else", ["personal/meetings/x.md"]),  # not named
        ("scribe", "voice:OTHER", "edit x.md", ["personal/meetings/x.md"]),  # other session
        ("scribe", "voice:1", "edit missing.md", ["personal/meetings/missing.md"]),  # no such note
        ("scribe", "voice:1", "edit project/_patterns/readme.md", ["project/_patterns/readme.md"]),
        ("scout", "voice:1", "edit x.md", ["personal/meetings/x.md"]),  # readers hold no grants
    ],
)
def test_grant_denials(
    client: TestClient, agent: str, session: str, text: str, paths: list[str]
) -> None:
    turn = say(client, text, "voice:1")
    r = client.post(
        "/grants",
        headers=N8N,
        json={
            "agent": agent,
            "job_id": "j",
            "session_id": session,
            "turn_id": turn,
            "paths": paths,
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "grant_denied"
    r = client.post(
        "/grants",
        headers=N8N,
        json={
            "agent": agent,
            "job_id": "j",
            "session_id": "voice:1",
            "turn_id": "unknown-turn",
            "paths": paths,
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "grant_denied"


def test_subagent_suggestion_note_goes_to_inbox(client: TestClient, vault_root: Path) -> None:
    r = client.post(
        "/tools/write_note",
        headers=subagent(**{"X-Job": "j-3"}),
        json={"path": "personal/inbox/20261202-1000-scribe-suggest-x.md", "text": "Change X to Y"},
    )
    assert r.json()["status"] == "created"
    text = (vault_root / "personal/inbox/20261202-1000-scribe-suggest-x.md").read_text()
    assert "agent: scribe" in text and "job: j-3" in text
    r = client.post(
        "/tools/write_note",
        headers=subagent(),
        json={"path": "personal/meetings/new.md", "text": "t"},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "write_forbidden"


def test_orchestrator_needs_confirmation_then_confirm_flow(
    client: TestClient, vault_root: Path
) -> None:
    say(client, "add a line to x.md: call the vendor")
    r = client.post(
        "/tools/write_note",
        headers=sol(),
        json={"path": "personal/meetings/x.md", "text": "- call the vendor"},
    )
    body = r.json()
    assert body["status"] == "needs_confirmation" and body["expires_in_turns"] == 3
    assert (
        vault_root / "personal/meetings/x.md"
    ).read_text() == "Standup notes about kiwi pricing.\n"
    token = body["token"]
    assert body["confirm_prompt"] == (
        "Append 17 chars to personal/meetings/x.md: - call the vendor?"
    )

    # no new turn yet
    r = client.post("/tools/confirm_write", headers=sol(), json={"token": token})
    assert r.status_code == 409 and r.json()["error"]["code"] == "confirmation_invalid"
    # affirmative as the first turn after the token
    say(client, "Yes, go ahead.")
    r = client.post("/tools/confirm_write", headers=sol(), json={"token": token})
    assert r.status_code == 200 and r.json() == {
        "status": "appended",
        "path": "personal/meetings/x.md",
    }
    assert (vault_root / "personal/meetings/x.md").read_text().endswith("- call the vendor\n")
    # single use
    assert (
        client.post("/tools/confirm_write", headers=sol(), json={"token": token}).status_code == 404
    )


def test_confirmation_expires_after_three_turns(client: TestClient) -> None:
    say(client, "edit x")
    token = client.post(
        "/tools/write_note", headers=sol(), json={"path": "personal/meetings/x.md", "text": "t"}
    ).json()["token"]
    for t in ("one", "two", "three", "yes"):
        say(client, t)
    r = client.post("/tools/confirm_write", headers=sol(), json={"token": token})
    assert r.status_code == 409 and "expired" in r.json()["error"]["message"]


def test_token_from_another_session_is_rejected(client: TestClient, vault_root: Path) -> None:
    say(client, "edit x", "chat:1")
    token = client.post(
        "/tools/write_note", headers=sol(), json={"path": "personal/meetings/x.md", "text": "t"}
    ).json()["token"]
    say(client, "yes do it", "chat:1")
    say(client, "yes do it", "chat:2")
    other = sol(**{"X-Session": "chat:2"})
    r = client.post("/tools/confirm_write", headers=other, json={"token": token})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert not (vault_root / "personal/meetings/x.md").read_text().endswith("t\n")
    # still usable from its own session
    assert (
        client.post("/tools/confirm_write", headers=sol(), json={"token": token}).status_code == 200
    )
    # a different caller in the same session cannot use a token either
    say(client, "edit x again", "chat:1")
    token = client.post(
        "/tools/write_note", headers=sol(), json={"path": "personal/meetings/x.md", "text": "u"}
    ).json()["token"]
    say(client, "yes", "chat:1")
    r = client.post(
        "/tools/confirm_write", headers={**VOICE, "X-Session": "chat:1"}, json={"token": token}
    )
    assert r.status_code == 200  # the voice token is also the orchestrator, same session: allowed


@pytest.mark.parametrize(
    "path",
    [
        "machine/agents/sol/agent.md",
        "machine/agents/sol/memory.md",
        "machine/agents/sol/log/2026-12-02.md",
        "machine/agents/scribe/notes/x.md",
        "machine/shared/user.md",
        "../escape.md",
        "personal~1inbox~1x.md",
        "personal/inbox/../../escape.md",
        ".obsidian/app.md",
    ],
)
def test_protected_paths_denied_through_the_api(
    client: TestClient, path: str, vault_root: Path
) -> None:
    r = client.post("/tools/write_note", headers=sol(), json={"path": path, "text": "x"})
    assert r.status_code in (403, 422)
    assert r.json()["error"]["code"] in ("write_forbidden", "invalid_request")
    assert not (vault_root.parent / "escape.md").exists()


def test_orchestrator_writes_its_own_notes_and_journal(
    client: TestClient, vault_root: Path
) -> None:
    r = client.post(
        "/tools/write_note",
        headers=sol(),
        json={"path": "machine/agents/sol/journal/2026-12-02.md", "text": "- thought"},
    )
    assert r.json()["status"] == "created"
    assert (vault_root / "machine/agents/sol/journal/2026-12-02.md").is_file()


# -- turns, reports, journal, memory ---------------------------------------------------------


def test_turn_log_lines(client: TestClient, vault_root: Path, clock: Clock) -> None:
    say(client, "hello\nthere", "voice:1", "voice")
    clock.advance(seconds=3)
    client.post(
        "/turns",
        headers=N8N,
        json={
            "agent": "sol",
            "head": "job",
            "session": "voice:1",
            "role": "job",
            "text": "scout: found it",
            "job": "j-9",
            "path": "personal/inbox/r.md",
        },
    )
    lines = (vault_root / "machine/agents/sol/log/2026-12-02.md").read_text().splitlines()
    assert lines[0] == "- 10:00:00 · voice · user: hello ⏎ there"
    assert lines[1] == "- 10:00:03 · job · job: scout: found it [[personal/inbox/r.md]] (job j-9)"
    r = client.post(
        "/turns",
        headers=N8N,
        json={"agent": "scribe", "head": "chat", "session": "s", "role": "user", "text": "x"},
    )
    assert r.status_code == 422


def test_report_journal_and_name_resolution(client: TestClient, vault_root: Path) -> None:
    r = client.post(
        "/reports",
        headers=N8N,
        json={
            "agent": "The Scout",
            "job": "j-1",
            "source": "voice",
            "title": "Pricing Notes: Q4!",
            "text": "long text",
        },
    )
    assert r.json()["path"] == "personal/inbox/20261202-1000-scout-pricing-notes-q4.md"
    text = (vault_root / r.json()["path"]).read_text()
    assert text.startswith(
        "---\ncreated: 2026-12-02\nsource: voice\nagent: scout\nagent_version: 1\ntype: report\njob: j-1\n---\n"
    )
    again = client.post(
        "/reports",
        headers=N8N,
        json={
            "agent": "scout",
            "job": "j-2",
            "source": "voice",
            "title": "Pricing Notes: Q4!",
            "text": "t",
        },
    )
    assert again.json()["path"].endswith("-q4-2.md")
    r = client.post(
        "/agents/scout/journal",
        headers=N8N,
        json={"text": "did the thing", "job": "j-1", "path": "personal/inbox/r.md"},
    )
    assert r.status_code == 200
    assert (
        vault_root / "machine/agents/scout/journal/2026-12-02.md"
    ).read_text() == "- 10:00 · did the thing [[personal/inbox/r.md]] (job j-1)\n"
    assert client.post("/agents/ghost/journal", headers=N8N, json={"text": "x"}).status_code == 404


def test_memory_put_and_consolidation_input(
    client: TestClient, vault_root: Path, clock: Clock
) -> None:
    client.post("/agents/scout/journal", headers=N8N, json={"text": "first job"})
    say(client, "remember my test word is kiwi")
    r = client.get("/agents/scout/consolidation-input", headers=CONSOLIDATE)
    body = r.json()
    assert "first job" in body["journal"] and body["log"] is None and body["user"] is None
    sol_in = client.get("/agents/sol/consolidation-input", headers=CONSOLIDATE).json()
    assert "remember my test word is kiwi" in sol_in["log"] and "short answers" in sol_in["user"]

    assert (
        client.put(
            "/agents/scout/memory",
            headers=CONSOLIDATE,
            json={"text": "x" * 2201, "through": "2026-12-02"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/agents/scout/memory",
            headers=CONSOLIDATE,
            json={"text": "v1", "through": "2026-12-01"},
        ).status_code
        == 200
    )
    clock.advance(days=1)
    client.post("/agents/scout/journal", headers=N8N, json={"text": "second job"})
    assert client.put(
        "/agents/scout/memory", headers=CONSOLIDATE, json={"text": "v2", "through": "2026-12-02"}
    ).json() == {"path": "machine/agents/scout/memory.md", "chars": 2}
    d = vault_root / "machine/agents/scout"
    assert (d / "memory.md").read_text() == "v2\n" and (d / "memory.prev.md").read_text() == "v1\n"
    assert "consolidated through 2026-12-02" in (d / "journal/2026-12-03.md").read_text()
    after = client.get("/agents/scout/consolidation-input", headers=CONSOLIDATE).json()
    assert after["since"] == "2026-12-03" and after["memory"] == "v2\n"
    assert "second job" in after["journal"] and "first job" not in after["journal"]
    assert "consolidated through" not in after["journal"]

    assert (
        client.put(
            "/shared/user", headers=CONSOLIDATE, json={"text": "u" * 1401, "through": "2026-12-02"}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/shared/user",
            headers=CONSOLIDATE,
            json={"text": "likes kiwi", "through": "2026-12-02"},
        ).status_code
        == 200
    )
    assert (vault_root / "machine/shared/user.md").read_text() == "likes kiwi\n"


# -- prompts -------------------------------------------------------------------------------


def prompt(client: TestClient, name: str = "orchestrator", **params: str) -> dict:
    r = client.get(f"/agents/{name}/prompt", headers=N8N, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_prompt_fields_and_sections(client: TestClient) -> None:
    p = prompt(client, instance="voice", session="voice:1")
    assert (p["name"], p["version"], p["role"], p["tool_profile"]) == (
        "sol",
        1,
        "orchestrator",
        "orchestrator",
    )
    assert (p["tts_voice"], p["greeting"], p["max_iterations"], p["enabled"]) == (
        "af_heart",
        "Sol here.",
        5,
        True,
    )
    msg = p["system_message"]
    assert "You are Sol (sol@1)" in msg and "Wednesday 2026-12-02" in msg
    assert "short answers" in msg  # user.md
    assert "- scout:" in msg and "- sol:" not in msg  # roster
    assert "Speak briefly" in msg  # the voice brief, not the long body
    assert "chief of staff, and the one assistant" not in msg


@pytest.mark.parametrize(("instance", "head"), [("voice", "voice"), ("text", "chat")])
def test_orchestrator_prompt_tells_the_model_to_read_confirm_prompt_verbatim(
    client: TestClient, instance: str, head: str
) -> None:
    msg = prompt(client, instance=instance, head=head)["system_message"]
    assert (
        "When write_note returns needs_confirmation, put its confirm_prompt to the owner "
        "exactly as given and nothing else, then wait for their answer."
    ) in msg


def test_text_instance_cloud_uses_the_full_body(client: TestClient) -> None:
    local = prompt(client, instance="text", model="local")["system_message"]
    cloud = prompt(client, instance="text", model="cloud")["system_message"]
    assert "Speak briefly" in local and "chief of staff, and the one assistant" not in local
    assert "chief of staff, and the one assistant" in cloud


def test_subagent_prompt_has_own_memory_and_index(client: TestClient, vault_root: Path) -> None:
    (vault_root / "machine/agents/scout/memory.md").write_text("Scout remembers kiwi.\n")
    (vault_root / "machine/agents/scout/index.md").write_text(
        "# scout index\n- pricing in personal/meetings/x.md\n"
    )
    p = prompt(client, "Scout", instance="subagent")
    assert p["name"] == "scout" and p["role"] == "subagent" and p["pending_ids"] == []
    msg = p["system_message"]
    assert "Scout remembers kiwi." in msg and "scout index" in msg and "SUMMARY:" in msg
    assert "short answers" not in msg and "## roster" not in msg


def test_subagent_prompt_local_truncates_a_long_cloud_body(
    client: TestClient, vault_root: Path
) -> None:
    path = vault_root / "machine/agents/kit/agent.md"
    path.write_text(path.read_text() + "\n" + "long " * 1500)
    local = prompt(client, "kit", instance="subagent", model="local")["system_message"]
    cloud = prompt(client, "kit", instance="subagent", model="cloud")["system_message"]
    assert "[truncated]" in local and est_tokens(local) < 1900
    assert "[truncated]" not in cloud and est_tokens(cloud) > 1900


def test_prompt_errors(client: TestClient) -> None:
    r = client.get("/agents/nobody/prompt?instance=subagent", headers=N8N)
    assert r.status_code == 404 and r.json()["error"]["code"] == "agent_not_found"
    r = client.get("/agents/sol/prompt?instance=subagent", headers=N8N)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_subagent"
    r = client.get("/agents/scout/prompt?instance=voice", headers=N8N)
    assert r.status_code == 422


def test_prompt_budgets(client: TestClient, vault_root: Path, clock: Clock) -> None:
    (vault_root / "machine/agents/sol/memory.md").write_text("m" * 2200)
    (vault_root / "machine/shared/user.md").write_text("u" * 1400)
    (vault_root / "machine/agents/scribe/memory.md").write_text("m" * 2200)
    (vault_root / "machine/agents/scribe/index.md").write_text("i" * 1500)
    for i in range(80):
        clock.advance(seconds=1)
        say(client, f"line {i} " + "word " * 40, "voice:1", "voice")
    for i in range(6):
        client.post(
            "/pending",
            headers=N8N,
            json={
                "job_id": f"j-{i}",
                "agent": "scout",
                "task": "t" * 300,
                "status": "done",
                "summary": "s" * 900,
                "path": "personal/inbox/" + "p" * 60 + ".md",
                "caller": "voice",
                "session_id": "voice:1",
            },
        )
    voice = prompt(client, instance="voice")["system_message"]
    text = prompt(client, instance="text")["system_message"]
    assert est_tokens(voice) + TOOL_SCHEMA_TOKENS["voice"] <= 3400
    assert est_tokens(text) + TOOL_SCHEMA_TOKENS["text"] <= 4000
    # the budgets are not trivially met: the big inputs really are in there
    assert "m" * 2000 in voice and "u" * 1300 in voice and "line 79" in voice
    assert est_tokens(text) > est_tokens(voice)
    sub = prompt(client, "scribe", instance="subagent")["system_message"]
    assert est_tokens(sub) + TOOL_SCHEMA_TOKENS["subagent"] + 600 <= 3900
    assert "m" * 2000 in sub and "i" * 1400 in sub


def test_voice_line_appears_in_the_text_prompt(client: TestClient) -> None:
    say(client, "my test word is kiwi", "voice:abc", "voice")
    client.post(
        "/turns",
        headers=N8N,
        json={
            "agent": "sol",
            "head": "voice",
            "session": "voice:abc",
            "role": "assistant",
            "text": "Noted, kiwi.",
        },
    )
    p = prompt(client, instance="text", head="chat", session="chat:77")["system_message"]
    assert "· voice · user: my test word is kiwi" in p
    assert "· voice · assistant: Noted, kiwi." in p
    # and the other way round
    say(client, "what did I say on telegram", "tg:5", "telegram")
    v = prompt(client, instance="voice", head="voice", session="voice:new")["system_message"]
    assert "· telegram · user: what did I say on telegram" in v


# -- schedules -----------------------------------------------------------------------------


def due(client: TestClient, frm: str, to: str) -> list[dict]:
    r = client.get("/schedules/due", headers=N8N, params={"from": frm, "to": to})
    assert r.status_code == 200, r.text
    return r.json()


def test_evening_wrap_due_around_2100_local(client: TestClient) -> None:
    got = due(client, "2026-12-02T20:55:00+01:00", "2026-12-02T21:05:00+01:00")
    assert [(d["agent"], d["id"]) for d in got] == [("scribe", "evening-wrap")]
    assert "wrap-up" in got[0]["task"]
    # the same instant expressed in UTC, and as naive local time
    assert [d["id"] for d in due(client, "2026-12-02T19:55:00Z", "2026-12-02T20:05:00Z")] == [
        "evening-wrap"
    ]
    assert [d["id"] for d in due(client, "2026-12-02T20:55:00", "2026-12-02T21:05:00")] == [
        "evening-wrap"
    ]


def test_schedules_windows(client: TestClient) -> None:
    assert due(client, "2026-12-02T21:00:01", "2026-12-02T21:10:00") == []  # after the fire time
    assert due(client, "2026-12-02T20:00:00", "2026-12-02T21:00:00") == []  # to is exclusive
    assert (
        due(client, "2026-12-02T21:00:00", "2026-12-02T21:00:01")[0]["id"] == "evening-wrap"
    )  # from inclusive
    both = due(client, "2026-12-02T06:00:00", "2026-12-02T22:00:00")
    assert [d["id"] for d in both] == ["inbox-digest", "evening-wrap"]
    assert len(due(client, "2026-12-02T00:00:00", "2026-12-04T00:00:00")) == 4
    assert (
        client.get(
            "/schedules/due",
            headers=N8N,
            params={"from": "2026-12-02T10:00", "to": "2026-12-01T10:00"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/schedules/due",
            headers=N8N,
            params={"from": "2026-12-01T10:00", "to": "2026-12-20T10:00"},
        ).status_code
        == 422
    )


def test_schedules_respect_days_and_enabled(client: TestClient, vault_root: Path) -> None:
    path = vault_root / "machine/agents/scribe/agent.md"
    text = path.read_text()
    path.write_text(text.replace('at: "21:00"\n    days: daily', 'at: "21:00"\n    days: mon,tue'))
    assert due(client, "2026-12-02T20:55:00", "2026-12-02T21:05:00") == []  # a Wednesday
    assert due(client, "2026-12-01T20:55:00", "2026-12-01T21:05:00")[0]["id"] == "evening-wrap"
    path.write_text(text.replace("max_iterations: 6", "max_iterations: 6\nenabled: false"))
    assert due(client, "2026-12-02T06:00:00", "2026-12-02T22:00:00") == []


# -- review fixes: concurrency, search recall ----------------------------------------------


def test_concurrent_turns_on_a_fresh_day_all_succeed(client: TestClient, vault_root: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    def post(i: int) -> int:
        return client.post(
            "/turns",
            headers=N8N,
            json={
                "agent": "sol",
                "head": "chat",
                "session": "chat:1",
                "role": "user",
                "text": f"line {i}",
                "turn_id": f"t-{i}",
            },
        ).status_code

    with ThreadPoolExecutor(16) as pool:
        codes = list(pool.map(post, range(16)))
    assert codes == [200] * 16
    log = next((vault_root / "machine/agents/sol/log").glob("*.md")).read_text()
    assert all(f"user: line {i}\n" in log for i in range(16))
    assert len(log.splitlines()) == 16

    def dup(_: int) -> int:
        return post(3)

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(dup, range(8))) == {409}


def test_natural_language_search_matches_words_in_different_places(client: TestClient) -> None:
    r = client.post(
        "/tools/search_notes", headers=sol(), json={"query": "what did I note about kiwi pricing"}
    )
    assert r.status_code == 200
    assert "personal/meetings/x.md" in [h["path"] for h in r.json()["results"]]


def test_search_falls_back_to_any_word(client: TestClient) -> None:
    r = client.post("/tools/search_notes", headers=sol(), json={"query": "kiwi zebra quartz mango"})
    assert "personal/meetings/x.md" in [h["path"] for h in r.json()["results"]]
