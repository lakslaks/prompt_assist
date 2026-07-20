"""File-based composition cache.

Cache key is a deterministic hash of pipeline name + sorted context values.
Results are stored as YAML files under {project_root}/cache/.

Design decisions:
- SHA-256 of a canonical JSON string — stable across Python runs
- Separate subdirectories per pipeline for easy targeted invalidation
- Cache stores the full ExecutionResult so callers get identical objects
  whether from cache or live composition
- No TTL — cache is invalidated explicitly on pipeline save/delete

Self-contained — only depends on models.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from engine.core.models import ComposedStep, ExecutionResult

_CACHE_DIR = "cache"


def _canonical(pipeline_name: str, context: dict[str, Any]) -> str:
    """Produce a stable canonical string for hashing."""
    payload = {
        "pipeline": pipeline_name,
        "context": dict(sorted(context.items())),
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=True)


def make_key(pipeline_name: str, context: dict[str, Any]) -> str:
    """Return a deterministic cache key for a pipeline + context pair."""
    digest = hashlib.sha256(_canonical(pipeline_name, context).encode()).hexdigest()
    return f"{pipeline_name}-{digest[:16]}"


def _cache_path(project_root: Path, cache_key: str) -> Path:
    pipeline_name = cache_key.rsplit("-", 1)[0]
    return project_root / _CACHE_DIR / pipeline_name / f"{cache_key}.yaml"


def _result_to_dict(result: ExecutionResult) -> dict:
    return {
        "pipeline_name": result.pipeline_name,
        "context": result.context,
        "cache_key": result.cache_key,
        "called_model": result.called_model,
        "model_response": result.model_response,
        "steps": [
            {
                "step_id": s.step_id,
                "class_name": s.class_name,
                "template": s.template,
                "composed_prompt": s.composed_prompt,
            }
            for s in result.steps
        ],
    }


def _result_from_dict(data: dict) -> ExecutionResult:
    return ExecutionResult(
        pipeline_name=data["pipeline_name"],
        context=data.get("context", {}),
        cache_key=data.get("cache_key"),
        called_model=data.get("called_model", False),
        model_response=data.get("model_response"),
        steps=[ComposedStep(**s) for s in data.get("steps", [])],
    )


def write(project_root: Path, result: ExecutionResult) -> str:
    """Write an ExecutionResult to cache. Returns the cache key."""
    if not result.cache_key:
        raise ValueError("ExecutionResult must have a cache_key before writing")

    path = _cache_path(project_root, result.cache_key)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w") as f:
        yaml.dump(_result_to_dict(result), f,
                  default_flow_style=False, allow_unicode=True)

    return result.cache_key


def read(project_root: Path, cache_key: str) -> ExecutionResult | None:
    """Read a cached ExecutionResult by key. Returns None if not found."""
    path = _cache_path(project_root, cache_key)
    if not path.exists():
        return None

    with open(path) as f:
        data = yaml.safe_load(f)

    return _result_from_dict(data)


def invalidate_pipeline(project_root: Path, pipeline_name: str) -> int:
    """Delete all cached results for a pipeline. Returns count deleted."""
    pipeline_cache = project_root / _CACHE_DIR / pipeline_name
    if not pipeline_cache.exists():
        return 0

    count = 0
    for path in pipeline_cache.glob("*.yaml"):
        path.unlink()
        count += 1

    if not any(pipeline_cache.iterdir()):
        pipeline_cache.rmdir()

    return count


def list_keys(project_root: Path, pipeline_name: str | None = None) -> list[str]:
    """List all cache keys, optionally filtered by pipeline name."""
    cache_root = project_root / _CACHE_DIR
    if not cache_root.exists():
        return []

    if pipeline_name:
        return [
            p.stem
            for p in (cache_root / pipeline_name).glob("*.yaml")
            if p.is_file()
        ]

    return [
        p.stem
        for p in cache_root.rglob("*.yaml")
        if p.is_file()
    ]
