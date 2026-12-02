"""Environment-driven configuration, validated at the boundary."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ICE_SCHEMES = ("stun:", "stuns:", "turn:", "turns:")


MIN_TOKEN_LEN = 32


class ConfigError(ValueError):
    """A required secret is missing or too weak."""


class IceConfigError(ValueError):
    """ICE_SERVERS / ICE_TRANSPORT_POLICY is malformed."""


class IceServer(BaseModel):
    """One entry in RTCIceServer shape: ``urls`` plus TURN ``username``/``credential``."""

    model_config = ConfigDict(extra="forbid")

    urls: str | list[str]
    username: str | None = None
    credential: str | None = None

    @property
    def url_list(self) -> list[str]:
        return [self.urls] if isinstance(self.urls, str) else self.urls

    @model_validator(mode="after")
    def _check(self) -> IceServer:
        if not self.url_list:
            raise ValueError("ICE server has empty 'urls'")
        for url in self.url_list:
            if not url.startswith(ICE_SCHEMES):
                raise ValueError(f"ICE url {url!r} must start with one of {ICE_SCHEMES}")
        if self.is_turn and not (self.username and self.credential):
            raise ValueError(f"TURN server {self.urls!r} needs 'username' and 'credential'")
        return self

    @property
    def is_turn(self) -> bool:
        return any(u.startswith(("turn:", "turns:")) for u in self.url_list)

    def to_runner_dict(self) -> dict[str, Any]:
        """Shape accepted by Pipecat's ``PIPECAT_ICE_SERVERS`` (no null keys)."""
        return self.model_dump(exclude_none=True)


def parse_ice_servers(raw: str) -> list[IceServer]:
    """Parse the ICE_SERVERS env value: empty means none, otherwise a JSON list."""
    text = raw.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise IceConfigError(f"ICE_SERVERS is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise IceConfigError("ICE_SERVERS must be a JSON list of RTCIceServer objects")
    return [IceServer.model_validate(item) for item in data]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", populate_by_name=True)

    ollama_base_url: str = "http://ollama:11434"
    # One local model tag serves every local role (voice, n8n, local subagents). num_ctx 8192 and
    # keep_alive 30m are set server-side (OLLAMA_CONTEXT_LENGTH / OLLAMA_KEEP_ALIVE): Ollama's
    # /v1 endpoint ignores them per request.
    local_model: str = "qwen3:8b"

    speaches_base_url: str = "http://speaches:8000/v1"
    stt_model: str = "Systran/faster-whisper-small"
    tts_model: str = "speaches-ai/Kokoro-82M-v1.0-ONNX"
    tts_voice: str = "af_heart"

    vault_svc_url: str = "http://vault-svc:8080"
    vault_svc_token: str = Field(default="", validation_alias="VAULT_SVC_TOKEN_VOICE")
    n8n_run_subagent_url: str = "http://n8n:5678/webhook/run-subagent"
    # Shared secret: sent to n8n as X-Job-Token, and required on the nudge callback.
    job_token: str = ""
    # How n8n reaches this service (the callback_url base).
    voice_callback_base: str = "http://voice-agent:7860"
    lull_seconds: float = 6.0

    voice_port: int = 7860
    ice_servers: Annotated[list[IceServer], NoDecode] = []
    ice_transport_policy: Literal["all", "relay"] = "all"
    log_level: str = "INFO"

    # Browser-facing hardening (comma-separated lists; basic auth is off unless both are set).
    voice_allowed_origins: str = ""
    voice_allowed_hosts: str = ""
    voice_auth_user: str = ""
    voice_auth_password: str = ""

    @field_validator("ice_servers", mode="before")
    @classmethod
    def _parse_ice(cls, value: object) -> object:
        return parse_ice_servers(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _relay_needs_turn(self) -> Settings:
        if self.ice_transport_policy == "relay" and not any(s.is_turn for s in self.ice_servers):
            raise ValueError(
                "ICE_TRANSPORT_POLICY=relay requires a turn:/turns: entry in ICE_SERVERS"
            )
        return self

    @property
    def ollama_openai_url(self) -> str:
        """Ollama's OpenAI-compatible endpoint (the service expects the /v1 suffix)."""
        base = self.ollama_base_url.rstrip("/")
        return base if base.endswith("/v1") else f"{base}/v1"

    @property
    def allowed_origins(self) -> list[str]:
        local = [f"http://localhost:{self.voice_port}", f"http://127.0.0.1:{self.voice_port}"]
        return local + _split_csv(self.voice_allowed_origins)

    @property
    def allowed_hosts(self) -> list[str]:
        return ["localhost", "127.0.0.1", *_split_csv(self.voice_allowed_hosts)]

    @property
    def auth_enabled(self) -> bool:
        return bool(self.voice_auth_user and self.voice_auth_password)

    def check_startup(self) -> None:
        """Refuse to start with missing or weak secrets (called from ``main``)."""
        for name, value in (
            ("JOB_TOKEN", self.job_token),
            ("VAULT_SVC_TOKEN_VOICE", self.vault_svc_token),
        ):
            if len(value) < MIN_TOKEN_LEN:
                raise ConfigError(f"{name} must be set and at least {MIN_TOKEN_LEN} characters")
        if bool(self.voice_auth_user) != bool(self.voice_auth_password):
            raise ConfigError("VOICE_AUTH_USER and VOICE_AUTH_PASSWORD must be set together")


def _split_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]
