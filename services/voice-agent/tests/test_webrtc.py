"""Server-side ICE wiring: no Google defaults, TURN over TCP with credentials, relay policy."""

import json
import os

import pytest
from aiortc.rtcicetransport import connection_kwargs
from pipecat.transports.smallwebrtc import connection as webrtc_connection
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from voice_agent.config import parse_ice_servers
from voice_agent.webrtc import (
    NoDefaultStunMiddleware,
    apply_ice_transport_policy,
    export_ice_servers,
)

TURN = '[{"urls":"turn:coturn:3478?transport=tcp","username":"user","credential":"pass"}]'


def aiortc_config(conn: webrtc_connection.SmallWebRTCConnection):
    return conn.pc._RTCPeerConnection__configuration  # aiortc keeps it name-mangled


@pytest.fixture
def restore_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(webrtc_connection, "RTCConfiguration", webrtc_connection.RTCConfiguration)


def test_start_body_never_enables_default_ice_servers() -> None:
    async def raw(request: Request) -> PlainTextResponse:
        return PlainTextResponse((await request.body()).decode())

    async def echo(request: Request) -> JSONResponse:
        return JSONResponse(await request.json())

    app = Starlette(
        routes=[
            Route("/start", echo, methods=["POST"]),
            Route("/other", echo, methods=["POST"]),
            Route("/raw", raw, methods=["POST"]),
        ]
    )
    app.add_middleware(NoDefaultStunMiddleware)
    client = TestClient(app)

    sent = {"enableDefaultIceServers": True, "transport": "webrtc", "body": {"a": 1}}
    assert client.post("/start", json=sent).json() == {**sent, "enableDefaultIceServers": False}
    assert client.post("/other", json=sent).json() == sent  # other routes untouched
    assert client.post("/raw", content=b"not json").text == "not json"


def test_export_ice_servers_sets_and_clears_runner_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PIPECAT_ICE_SERVERS", raising=False)
    export_ice_servers(parse_ice_servers(TURN))
    assert json.loads(os.environ["PIPECAT_ICE_SERVERS"]) == [
        {"urls": "turn:coturn:3478?transport=tcp", "username": "user", "credential": "pass"}
    ]
    export_ice_servers([])
    assert "PIPECAT_ICE_SERVERS" not in os.environ


async def test_no_ice_servers_means_no_google_stun(restore_configuration: None) -> None:
    conn = webrtc_connection.SmallWebRTCConnection(ice_servers=[])
    assert aiortc_config(conn).iceServers == []  # [] (not None) disables aiortc's Google default
    assert connection_kwargs(aiortc_config(conn).iceServers) == {}


async def test_turn_tcp_with_credentials_reaches_aiortc(restore_configuration: None) -> None:
    servers = [webrtc_connection.IceServer(**s.to_runner_dict()) for s in parse_ice_servers(TURN)]
    conn = webrtc_connection.SmallWebRTCConnection(ice_servers=servers)
    kwargs = connection_kwargs(aiortc_config(conn).iceServers)
    assert kwargs["turn_server"] == ("coturn", 3478)
    assert kwargs["turn_transport"] == "tcp"
    assert (kwargs["turn_username"], kwargs["turn_password"]) == ("user", "pass")
    assert kwargs["turn_ssl"] is False
    assert "stun_server" not in kwargs


async def test_relay_policy_is_applied_to_new_connections(restore_configuration: None) -> None:
    default = webrtc_connection.SmallWebRTCConnection(ice_servers=[])
    assert aiortc_config(default).iceTransportPolicy.value == "all"

    apply_ice_transport_policy("relay")
    conn = webrtc_connection.SmallWebRTCConnection(ice_servers=[])
    cfg = aiortc_config(conn)
    assert cfg.iceTransportPolicy.value == "relay"
    assert cfg.bundlePolicy.value == "max-bundle"  # Pipecat's own setting is preserved
