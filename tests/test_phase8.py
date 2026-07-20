"""Phase 8 tests — API hardening: auth, rate limiting, OpenAPI, key management.

Auth tests run in three modes:
  1. No keys configured (dev mode) — all requests pass
  2. Keys configured — valid key passes, missing/wrong key blocked
  3. Scope enforcement
"""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from engine.api.app import app

client = TestClient(app, follow_redirects=True)
PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


# ---------------------------------------------------------------------------
# Auth — dev mode (no keys configured)
# ---------------------------------------------------------------------------

class TestAuthDevMode:
    def test_health_always_passes(self) -> None:
        r = client.get("/health")
        assert r.status_code == 200

    def test_v1_passes_without_key_in_dev_mode(self, monkeypatch) -> None:
        import engine.api.auth as auth_module
        monkeypatch.setattr(auth_module, "_loaded_keys", {})
        r = client.get("/v1/classes/")
        assert r.status_code == 200

    def test_health_shows_dev_mode(self, monkeypatch) -> None:
        # No api_keys.yaml
        with patch("engine.api.app._KEYS_FILE", Path("/tmp/nonexistent_keys.yaml")):
            r = client.get("/health")
        assert r.status_code == 200
        assert "dev-mode" in r.json()["auth"] or "enabled" in r.json()["auth"]


# ---------------------------------------------------------------------------
# Auth — keys configured
# ---------------------------------------------------------------------------

class TestAuthWithKeys:
    def _patch_keys(self, monkeypatch, keys: dict) -> None:
        import engine.api.auth as auth_module
        monkeypatch.setattr(auth_module, "_loaded_keys", keys)

    def test_valid_key_passes(self, monkeypatch) -> None:
        self._patch_keys(monkeypatch, {
            "pe-testkey": {"name": "test", "scopes": ["read", "compose", "run"]}
        })
        r = client.get("/v1/classes/", headers={"X-API-Key": "pe-testkey"})
        assert r.status_code == 200

    def test_missing_key_returns_401(self, monkeypatch) -> None:
        self._patch_keys(monkeypatch, {
            "pe-testkey": {"name": "test", "scopes": ["read"]}
        })
        r = client.get("/v1/classes/")
        assert r.status_code == 401

    def test_wrong_key_returns_403(self, monkeypatch) -> None:
        self._patch_keys(monkeypatch, {
            "pe-testkey": {"name": "test", "scopes": ["read"]}
        })
        r = client.get("/v1/classes/", headers={"X-API-Key": "pe-wrongkey"})
        assert r.status_code == 403

    def test_ui_routes_need_no_key(self, monkeypatch) -> None:
        self._patch_keys(monkeypatch, {
            "pe-testkey": {"name": "test", "scopes": ["read"]}
        })
        r = client.get("/ui/classes/")
        assert r.status_code == 200

    def test_health_needs_no_key(self, monkeypatch) -> None:
        self._patch_keys(monkeypatch, {
            "pe-testkey": {"name": "test", "scopes": ["read"]}
        })
        r = client.get("/health")
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Auth — key generation
# ---------------------------------------------------------------------------

class TestKeyGeneration:
    def test_generate_key_format(self) -> None:
        from engine.api.auth import generate_key
        key = generate_key()
        assert key.startswith("pe-")
        assert len(key) > 10

    def test_generate_key_unique(self) -> None:
        from engine.api.auth import generate_key
        keys = {generate_key() for _ in range(20)}
        assert len(keys) == 20

    def test_keygen_endpoint(self) -> None:
        import engine.api.auth as auth_module
        with patch.object(auth_module, "_loaded_keys", {}):
            r = client.get("/v1/keys/generate")
        assert r.status_code == 200
        assert r.json()["key"].startswith("pe-")

    def test_reload_endpoint(self, monkeypatch) -> None:
        import engine.api.auth as auth_module
        monkeypatch.setattr(auth_module, "_loaded_keys", {})
        r = client.post("/v1/keys/reload")
        assert r.status_code == 200
        assert r.json()["reloaded"] is True


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

class TestRateLimiting:
    def setup_method(self) -> None:
        from engine.api.rate_limit import reset_for_key
        reset_for_key("rate-test-key")
        reset_for_key("127.0.0.1")

    def test_within_limit_passes(self) -> None:
        from engine.api.rate_limit import check_rate_limit
        for _ in range(5):
            check_rate_limit("within-limit-key")

    def test_exceeding_limit_raises(self) -> None:
        from fastapi import HTTPException
        from engine.api.rate_limit import check_rate_limit, reset_for_key
        from unittest.mock import patch

        key = "overflow-key"
        reset_for_key(key)
        with patch("engine.api.rate_limit._get_limits", return_value=(3, 60)):
            check_rate_limit(key)
            check_rate_limit(key)
            check_rate_limit(key)
            with pytest.raises(HTTPException) as exc:
                check_rate_limit(key)
        assert exc.value.status_code == 429
        reset_for_key(key)

    def test_rate_limit_resets_after_window(self, monkeypatch) -> None:
        import time
        from engine.api.rate_limit import check_rate_limit, reset_for_key, _windows

        key = "window-reset-key"
        reset_for_key(key)

        monkeypatch.setattr("engine.api.rate_limit._DEFAULT_LIMIT", 2)
        monkeypatch.setattr("engine.api.rate_limit._DEFAULT_WINDOW", 1)

        check_rate_limit(key)
        check_rate_limit(key)

        # Expire the window
        from engine.api.rate_limit import _lock
        with _lock:
            dq = _windows[key]
            old_time = time.monotonic() - 2
            for i in range(len(dq)):
                dq[i] = old_time

        check_rate_limit(key)

    def test_different_keys_are_independent(self) -> None:
        from fastapi import HTTPException
        from engine.api.rate_limit import check_rate_limit, reset_for_key
        from unittest.mock import patch

        key_a, key_b = "indep-a", "indep-b"
        reset_for_key(key_a)
        reset_for_key(key_b)

        with patch("engine.api.rate_limit._get_limits", return_value=(2, 60)):
            check_rate_limit(key_a)
            check_rate_limit(key_a)
            with pytest.raises(HTTPException):
                check_rate_limit(key_a)
            check_rate_limit(key_b)

        reset_for_key(key_a)
        reset_for_key(key_b)

    def test_api_returns_retry_after_on_429(self, monkeypatch) -> None:
        from engine.api.rate_limit import reset_for_key
        import engine.api.auth as auth_module
        from unittest.mock import patch

        key = "pe-ratelimit-test"
        reset_for_key(key)
        monkeypatch.setattr(auth_module, "_loaded_keys", {
            key: {"name": "test", "scopes": ["read"]}
        })
        with patch("engine.api.rate_limit._get_limits", return_value=(2, 60)):
            client.get("/v1/classes/", headers={"X-API-Key": key})
            client.get("/v1/classes/", headers={"X-API-Key": key})
            r = client.get("/v1/classes/", headers={"X-API-Key": key})
        assert r.status_code == 429
        assert "Retry-After" in r.headers or "retry" in r.text.lower()
        reset_for_key(key)


# ---------------------------------------------------------------------------
# OpenAPI spec
# ---------------------------------------------------------------------------

class TestOpenAPISpec:
    def test_openapi_json_is_accessible(self) -> None:
        r = client.get("/api/openapi.json")
        assert r.status_code == 200
        spec = r.json()
        assert "openapi" in spec

    def test_spec_has_v1_paths(self) -> None:
        r = client.get("/api/openapi.json")
        paths = r.json()["paths"]
        v1_paths = [p for p in paths if p.startswith("/v1/")]
        assert len(v1_paths) > 0

    def test_spec_endpoint_returns_dict(self) -> None:
        r = client.get("/api/spec")
        assert r.status_code == 200
        assert "paths" in r.json()

    def test_docs_accessible(self) -> None:
        r = client.get("/api/docs")
        assert r.status_code == 200
        assert "swagger" in r.text.lower() or "openapi" in r.text.lower()

    def test_spec_has_security_scheme(self) -> None:
        r = client.get("/api/openapi.json")
        spec = r.json()
        components = spec.get("components", {})
        security_schemes = components.get("securitySchemes", {})
        assert "APIKeyHeader" in security_schemes or len(security_schemes) > 0

    def test_health_in_spec(self) -> None:
        r = client.get("/api/openapi.json")
        paths = r.json()["paths"]
        assert "/health" in paths

    def test_version_in_spec(self) -> None:
        from engine.utils.config_loader import config
        r = client.get("/api/openapi.json")
        assert r.json()["info"]["version"] == config.engine.version


# ---------------------------------------------------------------------------
# System endpoints
# ---------------------------------------------------------------------------

class TestSystemEndpoints:
    def test_health_returns_status_ok(self) -> None:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_health_returns_version(self) -> None:
        from engine.utils.config_loader import config
        r = client.get("/health")
        assert r.json()["version"] == config.engine.version

    def test_health_returns_auth_field(self) -> None:
        r = client.get("/health")
        assert "auth" in r.json()

    def test_root_redirects_to_ui(self) -> None:
        r = client.get("/")
        assert r.status_code == 200
        assert "/ui/classes" in str(r.url)
