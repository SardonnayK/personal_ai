import json

import pytest
from pydantic import ValidationError

from voice_agent.config import IceConfigError, Settings, parse_ice_servers


def test_empty_means_no_servers() -> None:
    assert parse_ice_servers("") == []
    assert parse_ice_servers("   ") == []
    assert parse_ice_servers("[]") == []


def test_stun() -> None:
    [server] = parse_ice_servers('[{"urls": "stun:stun.local:3478"}]')
    assert server.url_list == ["stun:stun.local:3478"] and not server.is_turn
    assert server.to_runner_dict() == {"urls": "stun:stun.local:3478"}


def test_turn_with_credentials_and_url_list() -> None:
    raw = json.dumps(
        [
            {
                "urls": ["turn:coturn:3478?transport=tcp", "turn:coturn:3478"],
                "username": "u",
                "credential": "secret",
            }
        ]
    )
    [server] = parse_ice_servers(raw)
    assert server.is_turn
    assert server.to_runner_dict() == {
        "urls": ["turn:coturn:3478?transport=tcp", "turn:coturn:3478"],
        "username": "u",
        "credential": "secret",
    }


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[{'urls': 'stun:x'}]",
        '{"urls": "stun:x"}',  # object, not a list
        '["stun:x"]',  # bare string, not RTCIceServer shape
    ],
)
def test_invalid_json_or_shape_fails_loudly(raw: str) -> None:
    with pytest.raises((IceConfigError, ValidationError)):
        parse_ice_servers(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '[{"urls": "turn:coturn:3478"}]',  # TURN without credentials
        '[{"urls": "turn:coturn:3478", "username": "u"}]',
        '[{"urls": "http://example.com"}]',  # wrong scheme
        '[{"urls": []}]',
        '[{"urls": "stun:x", "bogus": 1}]',
        "[{}]",
    ],
)
def test_invalid_entries_rejected(raw: str) -> None:
    with pytest.raises(ValidationError):
        parse_ice_servers(raw)


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(Settings.model_fields):
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.delenv("VAULT_SVC_TOKEN_VOICE", raising=False)
    s = Settings()
    assert s.ice_servers == [] and s.ice_transport_policy == "all"
    assert s.voice_port == 7860 and s.local_model == "qwen3:8b"
    assert s.lull_seconds == 6.0
    assert s.vault_svc_url == "http://vault-svc:8080" and s.vault_svc_token == ""
    assert s.ollama_openai_url == "http://ollama:11434/v1"
    assert s.speaches_base_url == "http://speaches:8000/v1"


def test_settings_reads_ice_servers_env_and_empty_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ICE_SERVERS", "")
    assert Settings().ice_servers == []
    monkeypatch.setenv(
        "ICE_SERVERS",
        '[{"urls":"turn:coturn:3478?transport=tcp","username":"u","credential":"c"}]',
    )
    monkeypatch.setenv("ICE_TRANSPORT_POLICY", "relay")
    s = Settings()
    assert s.ice_servers[0].is_turn and s.ice_transport_policy == "relay"


def test_settings_invalid_ice_servers_env_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ICE_SERVERS", "{broken")
    with pytest.raises(ValidationError):
        Settings()


def test_relay_policy_without_turn_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ICE_TRANSPORT_POLICY", "relay")
    monkeypatch.setenv("ICE_SERVERS", '[{"urls":"stun:x:3478"}]')
    with pytest.raises(ValidationError, match="relay"):
        Settings()
    monkeypatch.setenv("ICE_SERVERS", "")
    with pytest.raises(ValidationError, match="relay"):
        Settings()


def test_unknown_policy_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ICE_TRANSPORT_POLICY", "bogus")
    with pytest.raises(ValidationError):
        Settings()
