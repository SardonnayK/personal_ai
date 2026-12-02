"""Entry point: ``python -m voice_agent`` starts Pipecat's runner for SmallWebRTC.

The runner finds the ``bot`` coroutine on this (``__main__``) module.
"""

from __future__ import annotations

import sys

from loguru import logger
from pipecat.runner import run as runner
from pipecat.runner.run import main as runner_main

from voice_agent.bot import bot, get_settings
from voice_agent.dtls import apply_dtls_version_cap
from voice_agent.jobs import STATE, install_internal_routes
from voice_agent.webrtc import (
    apply_ice_transport_policy,
    export_ice_servers,
    install_routes_and_middleware,
)

__all__ = ["bot", "main"]


def _configure_logging() -> None:
    # The runner installs its own DEBUG sink in main(); replace it once the server starts.
    logger.remove()
    logger.add(sys.stderr, level=get_settings().log_level.upper())


def main() -> None:
    settings = get_settings()  # fails loudly on invalid ICE_SERVERS and friends
    apply_dtls_version_cap()
    export_ice_servers(settings.ice_servers)
    apply_ice_transport_policy(settings.ice_transport_policy)
    install_routes_and_middleware(_configure_logging)
    install_internal_routes(runner.app, STATE, settings.job_token)
    sys.argv = [
        sys.argv[0],
        "-t",
        "webrtc",
        "--host",
        "0.0.0.0",
        "--port",
        str(settings.voice_port),
    ]
    runner_main()


if __name__ == "__main__":
    main()
