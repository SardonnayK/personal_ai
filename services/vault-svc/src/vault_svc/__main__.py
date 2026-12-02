"""CLI: ``python -m vault_svc serve | validate [--vault PATH]``."""

import argparse
import os
import sys
from pathlib import Path

from .agents import AgentRegistry


def _validate(vault: str | None) -> int:
    root = Path(vault or os.environ.get("VAULT_PATH", "")).expanduser()
    if not root.is_dir():
        print(f"ERROR: vault '{root}' is not a directory (pass --vault or set VAULT_PATH)")
        return 2
    snap = AgentRegistry(root / "machine" / "agents").snapshot()
    for err in snap.errors:
        print(f"ERROR {err}")
    for warn in snap.warnings:
        print(f"WARN  {warn}")
    ok = [a.name + "@" + str(a.meta.version) for a in snap.agents.values()]
    print(f"{len(ok)} valid agent(s): {', '.join(sorted(ok)) or 'none'}")
    print("OK" if snap.ok else f"FAILED: {len(snap.errors)} error(s)")
    return 0 if snap.ok else 1


def _serve() -> int:
    import uvicorn

    from .app import Settings, create_app

    settings = Settings.from_env()
    if not (settings.token_n8n or settings.token_voice or settings.token_consolidate):
        print("ERROR: set at least one of VAULT_SVC_TOKEN_N8N, _VOICE, _CONSOLIDATE")
        return 2
    try:
        settings.validate()
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2
    if not settings.vault_path.is_dir():
        print(f"ERROR: VAULT_PATH '{settings.vault_path}' is not a directory")
        return 2
    snap = AgentRegistry(settings.vault_path / "machine" / "agents").snapshot()
    for err in snap.errors:
        print(f"WARN agent definition: {err}", file=sys.stderr)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vault_svc")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="run the HTTP API")
    val = sub.add_parser("validate", help="validate agent definitions")
    val.add_argument("--vault", help="vault root (default: $VAULT_PATH)")
    args = parser.parse_args(argv)
    return _serve() if args.cmd == "serve" else _validate(args.vault)


if __name__ == "__main__":
    sys.exit(main())
