import shutil
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from vault_svc.app import Settings, create_app

REPO = Path(__file__).resolve().parents[3]
SEEDS = REPO / "config" / "agents-seed"
TZ = ZoneInfo("Europe/Berlin")

T_N8N = "n8n-" + "a" * 40
T_VOICE = "voice-" + "b" * 40
T_CONS = "cons-" + "c" * 40
N8N = {"Authorization": "Bearer " + T_N8N}
VOICE = {"Authorization": "Bearer " + T_VOICE}
CONSOLIDATE = {"Authorization": "Bearer " + T_CONS}


class Clock:
    """A settable clock in the vault-svc time zone."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 10, 0, 0, tzinfo=TZ)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)


def subagent(**over: str) -> dict[str, str]:
    """n8n headers acting as a subagent (identity fixed by the canvas)."""
    return {**N8N, "X-Caller-Agent": "scribe", **over}


def sol(**over: str) -> dict[str, str]:
    """n8n headers acting as the orchestrator."""
    return {**N8N, "X-Caller-Agent": "sol", "X-Session": "chat:1", **over}


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def vault_root(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    for d in (
        "personal/inbox",
        "personal/daily",
        "personal/meetings",
        "project/_patterns",
        "machine/shared",
    ):
        (root / d).mkdir(parents=True)
    (root / "machine/shared/user.md").write_text("The owner likes short answers.\n")
    for seed in sorted(SEEDS.iterdir()):
        dest = root / "machine/agents" / seed.name
        shutil.copytree(seed, dest)
        (dest / "memory.md").write_text("")
        (dest / "journal").mkdir()
    (root / "machine/agents/sol/log").mkdir()
    (root / "personal/meetings/x.md").write_text("Standup notes about kiwi pricing.\n")
    (root / "project/_patterns/readme.md").write_text("# patterns\n")
    return root


@pytest.fixture
def settings(vault_root: Path, tmp_path: Path) -> Settings:
    return Settings(
        vault_path=vault_root,
        data_dir=tmp_path / "data",
        tz="Europe/Berlin",
        token_n8n=T_N8N,
        token_voice=T_VOICE,
        token_consolidate=T_CONS,
    )


@pytest.fixture
def make_client(settings: Settings, clock: Clock) -> Callable[[], TestClient]:
    """Create a fresh app over the same vault and data dir (simulates a restart)."""
    return lambda: TestClient(create_app(settings, clock), raise_server_exceptions=False)


@pytest.fixture
def client(make_client: Callable[[], TestClient]) -> TestClient:
    return make_client()


def say(client: TestClient, text: str, session: str = "chat:1", head: str = "chat") -> str:
    """Log a user turn as the heads do, and return its turn id."""
    r = client.post(
        "/turns",
        headers=N8N,
        json={"agent": "sol", "head": head, "session": session, "role": "user", "text": text},
    )
    assert r.status_code == 200, r.text
    return r.json()["turn_id"]
