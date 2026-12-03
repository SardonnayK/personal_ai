"""Origin, Host, basic auth and single-session guards; token checks at startup."""

import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pipecat.frames.frames import LLMFullResponseEndFrame, LLMFullResponseStartFrame, LLMTextFrame
from pipecat.tests.utils import run_test

import voice_agent.__main__ as entry
from voice_agent.bot import get_settings
from voice_agent.config import ConfigError, Settings
from voice_agent.jobs import VoiceState, install_internal_routes
from voice_agent.processors import TextCleaner
from voice_agent.security import install_security

LOCAL = "http://localhost:7860"
TOKEN = "x" * 32


def make_app(state: VoiceState | None = None, **auth: str) -> TestClient:
    state = state or VoiceState()
    app = FastAPI()

    @app.post("/start")
    async def start() -> dict[str, str]:
        return {"sessionId": "s"}

    @app.post("/api/offer")
    async def offer() -> dict[str, str]:
        return {"pc_id": "pc1"}

    @app.get("/client/")
    async def client_page() -> str:
        return "ui"

    install_internal_routes(app, state, "jt")
    install_security(
        app,
        state=state,
        hosts=["localhost", "127.0.0.1"],
        origins=[LOCAL, "http://127.0.0.1:7860"],
        **auth,
    )
    return TestClient(app, base_url="http://localhost:7860")


def test_disallowed_origin_is_rejected_and_allowed_one_accepted() -> None:
    client = make_app()
    assert client.post("/start", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/start", headers={"Origin": LOCAL}).status_code == 200
    assert client.post("/start").status_code == 200  # no Origin: not a browser cross-site call


def test_bad_host_is_rejected_but_internal_accepts_the_docker_name() -> None:
    client = make_app()
    assert client.post("/start", headers={"Host": "evil.example"}).status_code == 400
    assert client.post("/start", headers={"Host": "voice-agent:7860"}).status_code == 400
    assert client.post("/start", headers={"Host": "127.0.0.1:7860"}).status_code == 200
    internal = client.get("/internal/status", headers={"Host": "voice-agent:7860"})
    assert internal.status_code == 200
    assert client.get("/internal/status", headers={"Host": "evil.example"}).status_code == 400
    nudge = client.post(
        "/internal/jobs/j-1", headers={"Host": "voice-agent:7860", "X-Job-Token": "jt"}
    )
    assert nudge.status_code == 202


def basic(user: str, password: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def test_basic_auth_is_required_when_configured() -> None:
    client = make_app(auth_user="me", auth_password="pw")
    for method, path in (
        ("POST", "/start"),
        ("POST", "/api/offer"),
        ("GET", "/client/"),
    ):
        assert client.request(method, path).status_code == 401
        assert client.request(method, path, headers=basic("me", "bad")).status_code == 401
        assert client.request(method, path, headers=basic("me", "pw")).status_code == 200
    assert client.get("/client/").headers["www-authenticate"].startswith("Basic")
    # n8n has no basic auth: /internal/* relies on X-Job-Token
    assert client.get("/internal/status").status_code == 200


def test_no_auth_by_default() -> None:
    assert make_app().post("/start").status_code == 200


def test_a_second_session_is_rejected_with_409() -> None:
    state = VoiceState()
    client = make_app(state)
    assert client.post("/api/offer", json={"sdp": "x", "type": "offer"}).status_code == 200
    # the first offer holds the slot while the bot starts
    # (within the guard, two near-simultaneous offers do not replace each other)
    assert client.post("/api/offer", json={"sdp": "x", "type": "offer"}).status_code == 409
    assert client.post("/start").status_code == 409
    # a renegotiation carries the live pc_id and is allowed
    assert client.post("/api/offer", json={"sdp": "x", "pc_id": "pc1"}).status_code == 200

    async def nothing() -> None:
        return None

    state.connect("voice:s1", nothing)
    assert client.post("/start").status_code == 409
    state.disconnect("voice:s1")
    assert client.post("/start").status_code == 200


def test_a_new_offer_or_start_supersedes_a_live_session_after_the_guard() -> None:
    state = VoiceState()
    closed: list[int] = []

    async def nothing() -> None:
        return None

    async def close() -> None:
        closed.append(1)

    client = make_app(state)
    state.connect("voice:old", nothing, close)
    state.inflight.add("j-1")
    offer = {"sdp": "x", "type": "offer"}
    assert client.post("/api/offer", json=offer).status_code == 409  # inside the guard
    assert closed == []

    state._claimed_at -= 10  # the old session has been up for a while
    assert client.post("/api/offer", json=offer).status_code == 200
    assert closed == [1]
    assert state.session_id is None and not state.inflight.full()
    assert state.busy  # the new offer holds the slot
    state.disconnect("voice:old")  # the old bot's own cleanup changes nothing

    state.connect("voice:new", nothing, close)
    state._claimed_at -= 10
    assert client.post("/start").status_code == 200
    assert closed == [1, 1] and not state.live


def test_settings_derive_origins_hosts_and_auth() -> None:
    s = Settings(
        voice_allowed_origins="https://a.ts.net, https://b.ts.net",
        voice_allowed_hosts="a.ts.net",
    )
    assert s.allowed_origins == [
        "http://localhost:7860",
        "http://127.0.0.1:7860",
        "https://a.ts.net",
        "https://b.ts.net",
    ]
    assert s.allowed_hosts == ["localhost", "127.0.0.1", "a.ts.net"]
    assert not s.auth_enabled


@pytest.mark.parametrize(
    ("job", "vault"), [("", TOKEN), (TOKEN, ""), ("short", TOKEN), (TOKEN, "y" * 31)]
)
def test_startup_fails_on_empty_or_short_tokens(job: str, vault: str) -> None:
    with pytest.raises(ConfigError):
        Settings(job_token=job, VAULT_SVC_TOKEN_VOICE=vault).check_startup()
    Settings(job_token=TOKEN, VAULT_SVC_TOKEN_VOICE=TOKEN).check_startup()


def test_main_exits_before_starting_the_runner_on_an_empty_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JOB_TOKEN", "")
    monkeypatch.setenv("VAULT_SVC_TOKEN_VOICE", TOKEN)
    get_settings.cache_clear()
    started: list[int] = []
    monkeypatch.setattr(entry, "runner_main", lambda: started.append(1))
    try:
        with pytest.raises(ConfigError):
            entry.main()
    finally:
        get_settings.cache_clear()
    assert started == []


async def test_unknown_delivered_marker_is_ignored() -> None:
    delivered: list[str] = []
    shown = {"j-0a1b2c3d"}
    frames = [
        LLMFullResponseStartFrame(),
        LLMTextFrame("Done. [delivered:j-0a1b2c3d][delivered:j-deadbeef][delivered:../x]"),
        LLMFullResponseEndFrame(),
    ]
    await run_test(
        TextCleaner(delivered.append, lambda job_id: job_id in shown), frames_to_send=frames
    )
    assert delivered == ["j-0a1b2c3d"]
