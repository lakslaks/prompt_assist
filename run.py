#!/usr/bin/env python3
"""Prompt Engine — startup script.

Usage:
    python run.py              # start the server
    python run.py keygen       # generate a new API key
    python run.py keygen save  # generate and append to api_keys.yaml
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).parent
_KEYS_FILE = _ROOT / "api_keys.yaml"


def _keygen(save: bool = False) -> None:
    from engine.api.auth import generate_key
    key = generate_key()
    print(f"\n  Generated key: {key}\n")

    if save:
        import yaml
        existing: dict = {}
        if _KEYS_FILE.exists():
            with open(_KEYS_FILE) as f:
                existing = yaml.safe_load(f) or {}

        keys_list = existing.get("keys", [])
        name = input("  Key name (e.g. my-app): ").strip() or "unnamed"
        keys_list.append({"key": key, "name": name, "scopes": ["compose", "run", "read"]})
        existing["keys"] = keys_list

        with open(_KEYS_FILE, "w") as f:
            import yaml as _yaml
            _yaml.dump(existing, f, default_flow_style=False, allow_unicode=True)

        print(f"  Saved to {_KEYS_FILE}")
        print("  Call POST /v1/keys/reload or restart to activate.\n")
    else:
        print(f"  Add to {_KEYS_FILE} and call POST /v1/keys/reload to activate.\n")
        print("  Example api_keys.yaml entry:")
        print(f"    keys:")
        print(f"      - key: \"{key}\"")
        print(f"        name: my-app")
        print(f"        scopes: [compose, run, read]\n")


def _serve() -> None:
    import uvicorn
    from engine.utils.config_loader import config

    auth_status = "enabled" if _KEYS_FILE.exists() else "dev-mode (no keys configured)"
    print(f"\n  ⬡ Prompt Engine {config.engine.version}")
    print(f"  Auth: {auth_status}")
    print(f"  Docs: http://{config.server.host}:{config.server.port}/api/docs")
    print(f"  UI:   http://{config.server.host}:{config.server.port}/ui/classes\n")

    uvicorn.run(
        "engine.api.app:app",
        host=config.server.host,
        port=config.server.port,
        reload=config.server.reload,
    )


if __name__ == "__main__":
    args = sys.argv[1:]

    if args and args[0] == "keygen":
        _keygen(save="save" in args)
    else:
        _serve()
