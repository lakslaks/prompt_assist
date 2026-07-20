"""API key authentication.

Keys are stored as a YAML file at {engine_root}/api_keys.yaml.
Format:
  keys:
    - key: "pe-abc123..."
      name: "my-app"
      scopes: ["compose", "run", "read"]

The file is read once at startup and cached. Keys are validated
against the X-API-Key header on every protected request.

Self-contained — only depends on config_loader.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader

from engine.utils.config_loader import config

_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
_KEYS_FILE = Path(__file__).parent.parent.parent / "api_keys.yaml"
_ENV_KEY = "PROMPT_ENGINE_API_KEY"

_loaded_keys: dict[str, dict] | None = None


def _load_keys() -> dict[str, dict]:
    """Load API keys from file or environment, cached after first load."""
    global _loaded_keys
    if _loaded_keys is not None:
        return _loaded_keys

    keys: dict[str, dict] = {}

    env_key = os.environ.get(_ENV_KEY)
    if env_key:
        keys[env_key] = {"name": "env", "scopes": ["compose", "run", "read", "write"]}

    if _KEYS_FILE.exists():
        with open(_KEYS_FILE) as f:
            raw = yaml.safe_load(f) or {}
        for entry in raw.get("keys", []):
            k = entry.get("key", "").strip()
            if k:
                keys[k] = {
                    "name": entry.get("name", "unnamed"),
                    "scopes": entry.get("scopes", ["compose", "run", "read"]),
                }

    _loaded_keys = keys
    return keys


def reload_keys() -> None:
    """Force a reload of the keys file. Useful after adding keys."""
    global _loaded_keys
    _loaded_keys = None
    _load_keys()


def generate_key() -> str:
    """Generate a new API key with the pe- prefix."""
    return "pe-" + secrets.token_urlsafe(32)


class AuthDisabled:
    """Sentinel — auth is disabled when no keys are configured."""


def require_api_key(
    key: Annotated[str | None, Security(_KEY_HEADER)] = None,
) -> dict | AuthDisabled:
    """FastAPI dependency that validates the X-API-Key header.

    If no keys are configured (first-run / dev mode), auth is skipped
    and a sentinel is returned. Once any key exists, all requests must
    present a valid key.
    """
    loaded = _load_keys()

    if not loaded:
        return AuthDisabled()

    if not key:
        raise HTTPException(
            status_code=401,
            detail="Missing X-API-Key header",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if key not in loaded:
        raise HTTPException(
            status_code=403,
            detail="Invalid API key",
        )

    return loaded[key]


def require_scope(scope: str):
    """Return a FastAPI dependency that checks a specific scope."""
    def _check(
        auth: Annotated[dict | AuthDisabled, Depends(require_api_key)],
    ) -> dict | AuthDisabled:
        if isinstance(auth, AuthDisabled):
            return auth
        if scope not in auth.get("scopes", []):
            raise HTTPException(
                status_code=403,
                detail=f"Key does not have '{scope}' scope",
            )
        return auth
    return _check
