"""Phase 5 tests — file-based cache.

Tests cover: key determinism, write/read roundtrip, invalidation,
cache hit in the execute API, and cache miss forcing recomputation.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api.app import app

client = TestClient(app, follow_redirects=True)
PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


# ---------------------------------------------------------------------------
# Cache module
# ---------------------------------------------------------------------------

class TestCacheKey:
    def test_same_inputs_same_key(self) -> None:
        from engine.core.cache import make_key
        k1 = make_key("my-pipe", {"tone": "formal", "user": "alice"})
        k2 = make_key("my-pipe", {"tone": "formal", "user": "alice"})
        assert k1 == k2

    def test_different_context_different_key(self) -> None:
        from engine.core.cache import make_key
        k1 = make_key("my-pipe", {"tone": "formal"})
        k2 = make_key("my-pipe", {"tone": "casual"})
        assert k1 != k2

    def test_different_pipeline_different_key(self) -> None:
        from engine.core.cache import make_key
        k1 = make_key("pipe-a", {"tone": "formal"})
        k2 = make_key("pipe-b", {"tone": "formal"})
        assert k1 != k2

    def test_context_order_independent(self) -> None:
        from engine.core.cache import make_key
        k1 = make_key("p", {"a": 1, "b": 2})
        k2 = make_key("p", {"b": 2, "a": 1})
        assert k1 == k2

    def test_key_contains_pipeline_name(self) -> None:
        from engine.core.cache import make_key
        key = make_key("my-pipeline", {})
        assert key.startswith("my-pipeline-")

    def test_key_length_is_consistent(self) -> None:
        from engine.core.cache import make_key
        k1 = make_key("p", {})
        k2 = make_key("pipeline-with-long-name", {"many": "keys", "and": "values"})
        assert len(k1.split("-")[-1]) == len(k2.split("-")[-1]) == 16


class TestCacheReadWrite:
    def _make_result(self, pipeline_name: str = "test", key: str = "test-abc123") -> Any:
        from engine.core.models import ComposedStep, ExecutionResult
        return ExecutionResult(
            pipeline_name=pipeline_name,
            context={"tone": "formal"},
            cache_key=key,
            steps=[ComposedStep(
                step_id="s1",
                class_name="tone-adjuster",
                template="formal",
                composed_prompt="Rewrite this formally.",
            )],
        )

    def test_write_creates_file(self, tmp_path: Path) -> None:
        from engine.core.cache import write
        result = self._make_result(key="test-abc123")
        write(tmp_path, result)
        assert (tmp_path / "cache" / "test" / "test-abc123.yaml").exists()

    def test_read_returns_none_for_missing(self, tmp_path: Path) -> None:
        from engine.core.cache import read
        assert read(tmp_path, "nonexistent-key") is None

    def test_roundtrip(self, tmp_path: Path) -> None:
        from engine.core.cache import read, write
        result = self._make_result(key="test-roundtrip")
        write(tmp_path, result)
        loaded = read(tmp_path, "test-roundtrip")
        assert loaded is not None
        assert loaded.pipeline_name == "test"
        assert loaded.steps[0].composed_prompt == "Rewrite this formally."
        assert loaded.context == {"tone": "formal"}

    def test_roundtrip_preserves_cache_key(self, tmp_path: Path) -> None:
        from engine.core.cache import read, write
        result = self._make_result(key="test-preservekey")
        write(tmp_path, result)
        loaded = read(tmp_path, "test-preservekey")
        assert loaded.cache_key == "test-preservekey"

    def test_write_requires_cache_key(self, tmp_path: Path) -> None:
        from engine.core.cache import write
        from engine.core.models import ExecutionResult
        result = ExecutionResult(pipeline_name="p", context={})
        with pytest.raises(ValueError, match="cache_key"):
            write(tmp_path, result)


class TestCacheInvalidation:
    def _write_entry(self, tmp_path: Path, pipeline: str, key: str) -> None:
        from engine.core.cache import write
        from engine.core.models import ExecutionResult
        result = ExecutionResult(
            pipeline_name=pipeline, context={}, cache_key=key
        )
        write(tmp_path, result)

    def test_invalidate_removes_pipeline_entries(self, tmp_path: Path) -> None:
        from engine.core.cache import invalidate_pipeline, list_keys
        self._write_entry(tmp_path, "pipe-a", "pipe-a-aaa")
        self._write_entry(tmp_path, "pipe-a", "pipe-a-bbb")
        self._write_entry(tmp_path, "pipe-b", "pipe-b-ccc")

        count = invalidate_pipeline(tmp_path, "pipe-a")
        assert count == 2
        assert list_keys(tmp_path, "pipe-a") == []
        assert list_keys(tmp_path, "pipe-b") == ["pipe-b-ccc"]

    def test_invalidate_nonexistent_returns_zero(self, tmp_path: Path) -> None:
        from engine.core.cache import invalidate_pipeline
        assert invalidate_pipeline(tmp_path, "ghost") == 0

    def test_list_keys_all(self, tmp_path: Path) -> None:
        from engine.core.cache import list_keys
        self._write_entry(tmp_path, "p1", "p1-key1")
        self._write_entry(tmp_path, "p2", "p2-key2")
        keys = list_keys(tmp_path)
        assert "p1-key1" in keys
        assert "p2-key2" in keys

    def test_list_keys_filtered(self, tmp_path: Path) -> None:
        from engine.core.cache import list_keys
        self._write_entry(tmp_path, "alpha", "alpha-k1")
        self._write_entry(tmp_path, "beta",  "beta-k2")
        keys = list_keys(tmp_path, "alpha")
        assert "alpha-k1" in keys
        assert "beta-k2" not in keys


# ---------------------------------------------------------------------------
# Execute API — cache integration
# ---------------------------------------------------------------------------

class TestExecuteAPICache:
    def _project(self, tmp_path: Path) -> Path:
        from engine.core.project import ensure_project_structure
        from engine.core.models import PipelineDefinition, PipelineStep, StepType
        from engine.core.pipeline_writer import save_pipeline

        ensure_project_structure(tmp_path)
        pipeline = PipelineDefinition(
            name="cache-test",
            entry="s1",
            steps=[PipelineStep(
                id="s1", type=StepType.prompt,
                class_name="tone-adjuster", template="formal",
            )],
        )
        save_pipeline(tmp_path, pipeline)
        return tmp_path

    def test_compose_returns_cache_key(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        r = client.post(
            f"/v1/execute/compose?project_root={root}",
            json={"pipeline_name": "cache-test", "context": {"content": "hello", "audience": "all"}},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["cache_key"] is not None
        assert data["cache_key"].startswith("cache-test-")

    def test_compose_writes_cache_file(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        r = client.post(
            f"/v1/execute/compose?project_root={root}",
            json={"pipeline_name": "cache-test", "context": {"content": "hello", "audience": "all"}},
        )
        key = r.json()["cache_key"]
        assert (root / "cache" / "cache-test" / f"{key}.yaml").exists()

    def test_repeat_compose_hits_cache(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        ctx = {"content": "test text", "audience": "managers"}
        r1 = client.post(f"/v1/execute/compose?project_root={root}",
                         json={"pipeline_name": "cache-test", "context": ctx})
        r2 = client.post(f"/v1/execute/compose?project_root={root}",
                         json={"pipeline_name": "cache-test", "context": ctx})

        assert r1.json()["cache_key"] == r2.json()["cache_key"]
        assert r1.json()["steps"][0]["composed_prompt"] == r2.json()["steps"][0]["composed_prompt"]

    def test_get_cached_by_key(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        r = client.post(
            f"/v1/execute/compose?project_root={root}",
            json={"pipeline_name": "cache-test", "context": {"content": "x", "audience": "y"}},
        )
        key = r.json()["cache_key"]

        r2 = client.get(f"/v1/execute/cache/{key}?project_root={root}")
        assert r2.status_code == 200
        assert r2.json()["cache_key"] == key

    def test_get_missing_cache_key_returns_404(self, tmp_path: Path) -> None:
        r = client.get(f"/v1/execute/cache/nonexistent-key?project_root={tmp_path}")
        assert r.status_code == 404

    def test_invalidate_pipeline_cache(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        client.post(
            f"/v1/execute/compose?project_root={root}",
            json={"pipeline_name": "cache-test", "context": {"content": "x", "audience": "y"}},
        )
        assert (root / "cache" / "cache-test").exists()

        r = client.delete(
            f"/v1/execute/cache?pipeline_name=cache-test&project_root={root}"
        )
        assert r.status_code == 200
        assert r.json()["invalidated"] == 1
        assert not list((root / "cache" / "cache-test").glob("*.yaml"))

    def test_pipeline_save_invalidates_cache(self, tmp_path: Path, monkeypatch) -> None:
        from engine.utils.config_loader import config
        monkeypatch.setattr(config, "prompt_blocks_root", PROMPT_BLOCKS)
        root = self._project(tmp_path)

        client.post(
            f"/v1/execute/compose?project_root={root}",
            json={"pipeline_name": "cache-test", "context": {"content": "x", "audience": "y"}},
        )
        assert list((root / "cache" / "cache-test").glob("*.yaml"))

        client.post(
            f"/ui/pipelines/save?project_root={root}",
            data={
                "pipeline_name": "cache-test",
                "pipeline_description": "updated",
                "step_id": ["s1"], "step_type": ["prompt"],
                "step_class": ["summariser"], "step_template": ["brief"],
                "step_next": [""],
                "cond_key": [""], "cond_op": ["eq"],
                "cond_val": [""], "cond_true": [""], "cond_false": [""],
                "fork_targets": [""],
            },
        )
        remaining = list((root / "cache" / "cache-test").glob("*.yaml"))
        assert remaining == []
