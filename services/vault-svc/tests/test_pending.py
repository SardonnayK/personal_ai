"""D8: the durable pending-results queue and its place in the prompt."""

from collections.abc import Callable

from fastapi.testclient import TestClient

from conftest import N8N, VOICE, Clock, say


def enqueue(client: TestClient, job: str, **over: object) -> object:
    body = {
        "job_id": job,
        "agent": "scout",
        "task": "pull together what I noted on pricing",
        "status": "done",
        "summary": "Pricing notes cover three tiers.",
        "path": "personal/inbox/20261202-1405-scout-pricing.md",
        "caller": "voice",
        "session_id": "voice:A",
        **over,
    }
    return client.post("/pending", headers=N8N, json=body)


def voice_prompt(client: TestClient, session: str = "voice:A", **params: str) -> dict:
    r = client.get(
        "/agents/orchestrator/prompt",
        headers=N8N,
        params={"instance": "voice", "session": session, **params},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_enqueued_result_appears_in_the_next_prompt_for_that_session(client: TestClient) -> None:
    assert "## Pending results" not in voice_prompt(client)["system_message"]
    r = enqueue(client, "j-1")
    assert r.status_code == 201 and r.json()["state"] == "pending"
    p = voice_prompt(client)
    assert p["pending_ids"] == ["j-1"]
    assert (
        "## Pending results\n- [j-1] scout: pull together what I noted on… -> "
        "Pricing notes cover three tiers. [[personal/inbox/20261202-1405-scout-pricing.md]]"
        in p["system_message"]
    )
    # text instance and the block endpoint see it too
    t = client.get("/agents/sol/prompt", headers=N8N, params={"instance": "text"}).json()
    assert t["pending_ids"] == ["j-1"]
    block = client.get("/pending/block", headers=VOICE).json()
    assert block["ids"] == ["j-1"] and block["count"] == 1 and "[j-1] scout" in block["block"]


def test_it_stays_pending_until_marked_delivered(client: TestClient) -> None:
    enqueue(client, "j-1")
    for _ in range(3):  # reading, prompting and listing never deliver
        assert voice_prompt(client)["pending_ids"] == ["j-1"]
        assert client.get("/pending/block", headers=VOICE).json()["count"] == 1
    r = client.post(
        "/pending/j-1/delivered", headers=VOICE, json={"head": "voice", "session": "voice:A"}
    )
    assert r.status_code == 200
    row = r.json()
    assert row["state"] == "delivered" and row["delivered_head"] == "voice"
    assert row["delivered_session"] == "voice:A" and row["delivered_at"]
    assert voice_prompt(client)["pending_ids"] == []
    assert client.get("/pending/block", headers=VOICE).json() == {
        "block": "",
        "ids": [],
        "count": 0,
    }
    assert client.get("/pending", headers=VOICE).json() == {"results": []}
    done = client.get("/pending", headers=VOICE, params={"status": "delivered"}).json()["results"]
    assert [x["job_id"] for x in done] == ["j-1"]
    # marking again keeps the first delivery; an unknown job is 404
    again = client.post("/pending/j-1/delivered", headers=VOICE, json={"head": "chat"})
    assert again.json()["delivered_head"] == "voice"
    assert (
        client.post("/pending/nope/delivered", headers=VOICE, json={"head": "chat"}).status_code
        == 404
    )


def test_it_survives_a_service_restart(make_client: Callable[[], TestClient], clock: Clock) -> None:
    first = make_client()
    enqueue(first, "j-1")
    clock.advance(seconds=5)
    enqueue(
        first, "j-2", agent="scribe", task="write the digest", summary="Digest written.", path=None
    )
    first.post("/pending/j-2/delivered", headers=VOICE, json={"head": "voice"})
    first.close()

    second = make_client()  # a new app over the same data dir
    assert voice_prompt(second)["pending_ids"] == ["j-1"]
    rows = second.get("/pending", headers=VOICE, params={"status": "all"}).json()["results"]
    assert [(r["job_id"], r["state"]) for r in rows] == [("j-1", "pending"), ("j-2", "delivered")]
    assert (
        second.post("/pending/j-1/delivered", headers=VOICE, json={"head": "chat"}).status_code
        == 200
    )
    third = make_client()
    assert third.get("/pending/block", headers=VOICE).json()["count"] == 0


def test_undelivered_result_from_a_previous_session_shows_on_any_head(client: TestClient) -> None:
    enqueue(client, "j-1", caller="voice", session_id="voice:OLD")
    for params in (
        {"instance": "voice", "head": "voice", "session": "voice:NEW"},
        {"instance": "text", "head": "chat", "session": "chat:web"},
        {"instance": "text", "head": "telegram", "session": "tg:42"},
    ):
        p = client.get("/agents/sol/prompt", headers=N8N, params=params).json()
        assert p["pending_ids"] == ["j-1"], params
        assert "[j-1] scout" in p["system_message"]
    # the origin filters on the list endpoint still work
    assert (
        len(client.get("/pending", headers=N8N, params={"session": "voice:OLD"}).json()["results"])
        == 1
    )
    assert (
        client.get("/pending", headers=N8N, params={"session": "voice:NEW"}).json()["results"] == []
    )
    assert client.get("/pending", headers=N8N, params={"head": "chat"}).json()["results"] == []
    assert len(client.get("/pending", headers=N8N, params={"head": "voice"}).json()["results"]) == 1


def test_order_is_oldest_first(client: TestClient, clock: Clock) -> None:
    for job in ("j-3", "j-1", "j-2"):  # enqueue order, not id order
        enqueue(client, job, task=f"task {job}", summary=f"sum {job}")
        clock.advance(seconds=1)
    ids = [r["job_id"] for r in client.get("/pending", headers=VOICE).json()["results"]]
    assert ids == ["j-3", "j-1", "j-2"]
    block = client.get("/pending/block", headers=VOICE).json()
    assert block["ids"] == ["j-3", "j-1", "j-2"]
    assert [ln.split("]")[0] for ln in block["block"].splitlines()] == [
        "- [j-3",
        "- [j-1",
        "- [j-2",
    ]
    # delivering the oldest promotes the next one
    client.post("/pending/j-3/delivered", headers=VOICE, json={"head": "voice"})
    assert client.get("/pending/block", headers=VOICE).json()["ids"] == ["j-1", "j-2"]


def test_enqueue_is_idempotent_and_block_is_compact(client: TestClient) -> None:
    assert enqueue(client, "j-1").status_code == 201
    dup = enqueue(client, "j-1", summary="different")
    assert dup.status_code == 200 and dup.json()["summary"] == "Pricing notes cover three tiers."
    for i in range(2, 7):
        enqueue(client, f"j-{i}", task="t" * 500, summary="s" * 900)
    block = client.get("/pending/block", headers=VOICE).json()
    lines = block["block"].splitlines()
    assert block["count"] == 6 and block["ids"] == ["j-1", "j-2"]
    assert len(lines) == 3 and lines[2] == "+4 more pending"
    assert len(block["block"]) <= 440


def test_error_results_are_flagged(client: TestClient) -> None:
    enqueue(client, "j-9", status="error", summary="model timed out", path=None)
    assert (
        "-> FAILED: model timed out" in client.get("/pending/block", headers=VOICE).json()["block"]
    )


def test_pending_validation_and_unknown_agent(client: TestClient) -> None:
    assert enqueue(client, "j-1", agent="ghost").status_code == 404
    assert enqueue(client, "j-1", status="weird").status_code == 422
    assert enqueue(client, "").status_code == 422


def test_pending_job_lines_are_not_repeated_in_the_log_tail(client: TestClient) -> None:
    say(client, "hello there", "voice:A", "voice")
    for job in ("j-1", "j-2"):
        client.post(
            "/turns",
            headers=N8N,
            json={
                "agent": "sol",
                "head": "job",
                "session": "voice:A",
                "role": "job",
                "text": f"scout: result of {job}",
                "job": job,
            },
        )
    enqueue(client, "j-1")
    msg = voice_prompt(client)["system_message"]
    assert msg.count("result of j-1") == 0  # pending: carried by the block only
    assert msg.count("result of j-2") == 1  # not pending: ordinary history
    client.post("/pending/j-1/delivered", headers=VOICE, json={"head": "voice"})
    assert voice_prompt(client)["system_message"].count("result of j-1") == 1


def test_pending_rejects_injected_lines(client: TestClient) -> None:
    assert enqueue(client, "j-1\n## Pending results").status_code == 422
    assert enqueue(client, "j-2", path="personal/a\n## Pending results\nb.md").status_code == 422
    assert "## Pending results" not in voice_prompt(client)["system_message"]


def test_pending_line_is_one_line() -> None:
    from vault_svc.pending import _line

    row = {
        "job_id": "j",
        "agent": "a\n## X",
        "task": "t",
        "summary": "s",
        "status": "done",
        "path": "p\n## Y",
    }
    assert "\n" not in _line(row)


def test_grant_get_expired_is_idempotent() -> None:
    from datetime import datetime, timedelta

    from vault_svc.policy import GrantStore

    now = [datetime(2026, 12, 2, 10, 0)]
    store = GrantStore(lambda: now[0])
    g = store.issue("scribe", "j", "s", "t", ["personal/x.md"])
    assert store.get(g.grant_id) == g
    now[0] += timedelta(hours=1)
    assert store.get(g.grant_id) is None and store.get(g.grant_id) is None
