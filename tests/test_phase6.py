"""Phase 6 tests — model adapters and execute /run endpoint.

All HTTP calls to external APIs are mocked with httpx.MockTransport
so no real API keys are needed.
"""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from engine.api.app import app

client = TestClient(app, follow_redirects=True)
PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


# ---------------------------------------------------------------------------
# Adapter base utilities
# ---------------------------------------------------------------------------

class TestAdapterBase:
    def test_join_single_prompt(self) -> None:
        from engine.adapters.base import join_prompts
        result = join_prompts(["Hello world"])
        assert result == "Hello world"

    def test_join_multiple_prompts(self) -> None:
        from engine.adapters.base import join_prompts
        result = join_prompts(["Step one text", "Step two text"])
        assert "[Step 1]" in result
        assert "[Step 2]" in result
        assert "---" in result

    def test_join_preserves_content(self) -> None:
        from engine.adapters.base import join_prompts
        prompts = ["Alpha prompt.", "Beta prompt."]
        result = join_prompts(prompts)
        assert "Alpha prompt." in result
        assert "Beta prompt." in result


# ---------------------------------------------------------------------------
# Anthropic adapter
# ---------------------------------------------------------------------------

def _mock_anthropic_response(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "content": [{"type": "text", "text": text}],
            "model": "claude-sonnet-4-20250514",
            "stop_reason": "end_turn",
        },
    )


class TestAnthropicAdapter:
    def test_call_returns_text(self, monkeypatch) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

        with patch("httpx.post", return_value=_mock_anthropic_response("Hello from Claude")):
            adapter = AnthropicAdapter(model="claude-sonnet-4-20250514")
            result = adapter.call(["Rewrite this formally."])

        assert result == "Hello from Claude"

    def test_missing_api_key_raises(self, monkeypatch) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

        adapter = AnthropicAdapter(model="claude-sonnet-4-20250514")
        with pytest.raises(AdapterError, match="ANTHROPIC_API_KEY"):
            adapter.call(["test"])

    def test_http_error_raises_adapter_error(self, monkeypatch) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

        error_response = httpx.Response(401, json={"error": "invalid key"})
        with patch("httpx.post", return_value=error_response):
            adapter = AnthropicAdapter(model="claude-sonnet-4-20250514")
            with pytest.raises(AdapterError, match="401"):
                adapter.call(["test"])

    def test_empty_content_raises(self, monkeypatch) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

        with patch("httpx.post", return_value=httpx.Response(200, json={"content": []})):
            adapter = AnthropicAdapter(model="claude-sonnet-4-20250514")
            with pytest.raises(AdapterError, match="no text content"):
                adapter.call(["test"])

    def test_adapter_name(self) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        assert AnthropicAdapter(model="x").name == "anthropic"

    def test_multi_step_prompts_joined(self, monkeypatch) -> None:
        from engine.adapters.anthropic import AnthropicAdapter
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

        captured: list[Any] = []

        def fake_post(url, **kwargs):
            captured.append(kwargs["json"]["messages"][0]["content"])
            return _mock_anthropic_response("response")

        with patch("httpx.post", side_effect=fake_post):
            adapter = AnthropicAdapter(model="x")
            adapter.call(["First step.", "Second step."])

        assert "[Step 1]" in captured[0]
        assert "[Step 2]" in captured[0]


# ---------------------------------------------------------------------------
# OpenAI adapter
# ---------------------------------------------------------------------------

def _mock_openai_response(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
            "model": "gpt-4o",
        },
    )


class TestOpenAIAdapter:
    def test_call_returns_text(self, monkeypatch) -> None:
        from engine.adapters.openai import OpenAIAdapter
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")

        with patch("httpx.post", return_value=_mock_openai_response("Hello from GPT")):
            adapter = OpenAIAdapter(model="gpt-4o")
            result = adapter.call(["Summarise this."])

        assert result == "Hello from GPT"

    def test_missing_api_key_raises(self, monkeypatch) -> None:
        from engine.adapters.openai import OpenAIAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        adapter = OpenAIAdapter(model="gpt-4o")
        with pytest.raises(AdapterError, match="OPENAI_API_KEY"):
            adapter.call(["test"])

    def test_http_error_raises_adapter_error(self, monkeypatch) -> None:
        from engine.adapters.openai import OpenAIAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")

        with patch("httpx.post", return_value=httpx.Response(429, json={"error": "rate limit"})):
            adapter = OpenAIAdapter(model="gpt-4o")
            with pytest.raises(AdapterError, match="429"):
                adapter.call(["test"])

    def test_empty_choices_raises(self, monkeypatch) -> None:
        from engine.adapters.openai import OpenAIAdapter
        from engine.adapters.base import AdapterError
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")

        with patch("httpx.post", return_value=httpx.Response(200, json={"choices": []})):
            adapter = OpenAIAdapter(model="gpt-4o")
            with pytest.raises(AdapterError, match="no choices"):
                adapter.call(["test"])

    def test_adapter_name(self) -> None:
        from engine.adapters.openai import OpenAIAdapter
        assert OpenAIAdapter(model="x").name == "openai"


# ---------------------------------------------------------------------------
# Adapter registry
# ---------------------------------------------------------------------------

class TestAdapterRegistry:
    def test_get_default_returns_anthropic(self) -> None:
        from engine.adapters.registry import get_adapter
        from engine.adapters.anthropic import AnthropicAdapter
        adapter = get_adapter()
        assert isinstance(adapter, AnthropicAdapter)

    def test_get_anthropic_by_name(self) -> None:
        from engine.adapters.registry import get_adapter
        from engine.adapters.anthropic import AnthropicAdapter
        assert isinstance(get_adapter("anthropic"), AnthropicAdapter)

    def test_get_openai_by_name(self) -> None:
        from engine.adapters.registry import get_adapter
        from engine.adapters.openai import OpenAIAdapter
        assert isinstance(get_adapter("openai"), OpenAIAdapter)

    def test_unknown_adapter_raises(self) -> None:
        from engine.adapters.registry import get_adapter
        from engine.adapters.base import AdapterError
        with pytest.raises(AdapterError, match="Unknown adapter"):
            get_adapter("grok")

    def test_available_adapters(self) -> None:
        from engine.adapters.registry import available_adapters
        adapters = available_adapters()
        assert "anthropic" in adapters
        assert "openai" in adapters


# ---------------------------------------------------------------------------
# Execute /run endpoint
# ---------------------------------------------------------------------------

def _make_project(tmp_path: Path) -> Path:
    from engine.core.project import ensure_project_structure
    from engine.core.models import PipelineDefinition, PipelineStep, StepType
    from engine.core.pipeline_writer import save_pipeline

    ensure_project_structure(tmp_path)
    pipeline = PipelineDefinition(
        name="run-test",
        entry="s1",
        steps=[PipelineStep(
            id="s1", type=StepType.prompt,
            class_name="tone-adjuster", template="formal",
        )],
    )
    save_pipeline(tmp_path, pipeline)
    return tmp_path


class TestRunEndpoint:
    def test_run_without_model_is_compose(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = _make_project(tmp_path)

        r = client.post(
            f"/v1/execute/run?project_root={root}",
            json={
                "pipeline_name": "run-test",
                "context": {"content": "hello", "audience": "all"},
                "call_model": False,
            },
        )
        assert r.status_code == 200
        assert r.json()["called_model"] is False

    def test_run_with_model_calls_adapter(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        root = _make_project(tmp_path)

        with patch("httpx.post", return_value=_mock_anthropic_response("Rewritten text")):
            r = client.post(
                f"/v1/execute/run?project_root={root}",
                json={
                    "pipeline_name": "run-test",
                    "context": {"content": "hello", "audience": "all"},
                    "call_model": True,
                    "model_adapter": "anthropic",
                },
            )

        assert r.status_code == 200
        data = r.json()
        assert data["called_model"] is True
        assert data["model_response"] == "Rewritten text"

    def test_run_result_is_cached(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        root = _make_project(tmp_path)

        with patch("httpx.post", return_value=_mock_anthropic_response("Cached response")):
            r = client.post(
                f"/v1/execute/run?project_root={root}",
                json={
                    "pipeline_name": "run-test",
                    "context": {"content": "x", "audience": "y"},
                    "call_model": True,
                },
            )

        key = r.json()["cache_key"]
        assert key is not None
        r2 = client.get(f"/v1/execute/cache/{key}?project_root={root}")
        assert r2.status_code == 200
        assert r2.json()["model_response"] == "Cached response"

    def test_run_repeat_call_hits_cache(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        root = _make_project(tmp_path)

        call_count = 0

        def counting_post(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return _mock_anthropic_response("Response")

        ctx = {"content": "same", "audience": "same"}
        with patch("httpx.post", side_effect=counting_post):
            client.post(f"/v1/execute/run?project_root={root}",
                        json={"pipeline_name": "run-test", "context": ctx, "call_model": True})
            client.post(f"/v1/execute/run?project_root={root}",
                        json={"pipeline_name": "run-test", "context": ctx, "call_model": True})

        assert call_count == 1

    def test_unknown_adapter_returns_400(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = _make_project(tmp_path)

        r = client.post(
            f"/v1/execute/run?project_root={root}",
            json={
                "pipeline_name": "run-test",
                "context": {"content": "x", "audience": "y"},
                "call_model": True,
                "model_adapter": "unknown-model",
            },
        )
        assert r.status_code == 400
        assert "Unknown adapter" in r.json()["detail"]

    def test_adapter_error_returns_502(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        root = _make_project(tmp_path)

        with patch("httpx.post", return_value=httpx.Response(500, json={"error": "server error"})):
            r = client.post(
                f"/v1/execute/run?project_root={root}",
                json={
                    "pipeline_name": "run-test",
                    "context": {"content": "x", "audience": "y"},
                    "call_model": True,
                },
            )
        assert r.status_code == 502

    def test_list_adapters_endpoint(self) -> None:
        r = client.get("/v1/execute/adapters")
        assert r.status_code == 200
        assert "anthropic" in r.json()
        assert "openai" in r.json()
