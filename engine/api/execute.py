"""Execute API routes.

Two execution modes:
  /compose  — deterministic composition only, always cached
  /run      — compose then optionally call a model

Cache behaviour:
  - Composition results cached by pipeline + context hash
  - Execution results (with model response) cached separately
  - Both served from cache on repeat identical calls
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from engine.adapters.base import AdapterError
from engine.adapters.registry import available_adapters, get_adapter
from engine.core import cache as cache_store
from engine.core.composer import CompositionError, compose
from engine.core.models import ExecutionRequest, ExecutionResult
from engine.core.project import load_context, load_pipeline
from engine.utils.config_loader import config

router = APIRouter()


def _resolve_project(project_root: str) -> Path:
    path = Path(project_root)
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"Project root not found: {path}")
    return path


def _compose_fresh(
    root: Path, request: ExecutionRequest, merged_context: dict
) -> ExecutionResult:
    """Run composition with no cache check — always recomputes."""
    try:
        pipeline = load_pipeline(root, request.pipeline_name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    try:
        composed_steps = compose(pipeline, merged_context, config.prompt_blocks_root)
    except CompositionError as e:
        raise HTTPException(status_code=422, detail=str(e))

    cache_key = cache_store.make_key(request.pipeline_name, merged_context)
    return ExecutionResult(
        pipeline_name=request.pipeline_name,
        context=merged_context,
        steps=composed_steps,
        called_model=False,
        cache_key=cache_key,
    )


@router.post("/compose", response_model=ExecutionResult)
def compose_pipeline(
    request: ExecutionRequest,
    project_root: str = Query(..., description="Absolute path to project root"),
) -> ExecutionResult:
    """Compose a pipeline against user context.

    Deterministic — no model call. Served from cache on repeat calls.
    """
    root = _resolve_project(project_root)

    file_context = load_context(root)
    merged_context = {**file_context, **request.context}

    cache_key = cache_store.make_key(request.pipeline_name, merged_context)
    cached = cache_store.read(root, cache_key)
    if cached and not cached.called_model:
        return cached

    result = _compose_fresh(root, request, merged_context)
    cache_store.write(root, result)
    return result


@router.post("/run", response_model=ExecutionResult)
def run(
    request: ExecutionRequest,
    project_root: str = Query(..., description="Absolute path to project root"),
) -> ExecutionResult:
    """Compose and optionally call a model.

    When call_model is False, behaves identically to /compose.
    When call_model is True, composes then sends all step prompts
    to the specified adapter (or the configured default).

    Execution results are cached separately from composition results
    so /compose and /run cache entries coexist without collision.
    """
    root = _resolve_project(project_root)

    if not request.call_model:
        return compose_pipeline(request, project_root)

    file_context = load_context(root)
    merged_context = {**file_context, **request.context}

    run_cache_key = cache_store.make_key(
        f"{request.pipeline_name}:run:{request.model_adapter or 'default'}",
        merged_context,
    )
    cached = cache_store.read(root, run_cache_key)
    if cached and cached.called_model:
        return cached

    result = _compose_fresh(root, request, merged_context)

    try:
        adapter = get_adapter(request.model_adapter)
    except AdapterError as e:
        raise HTTPException(status_code=400, detail=str(e))

    prompts = [step.composed_prompt for step in result.steps]
    try:
        response_text = adapter.call(prompts)
    except AdapterError as e:
        raise HTTPException(status_code=502, detail=str(e))

    result.model_response = response_text
    result.called_model = True
    result.cache_key = run_cache_key

    cache_store.write(root, result)
    return result


@router.post("/parse-context", response_model=dict)
def parse_context(payload: dict) -> dict:
    """Parse a raw context string (YAML, JSON, markdown, plaintext) into a dict.

    Accepts: {"raw": "<string>", "format": "<optional format>"}
    Used by the UI compose preview to resolve YAML context before calling /compose.
    """
    from engine.resolvers.input_resolver import InputFormat, resolve_auto, resolve_context
    raw = str(payload.get("raw", ""))
    fmt = payload.get("format")
    if not raw.strip():
        return {}
    if fmt:
        try:
            return resolve_context(raw, InputFormat(fmt))
        except (ValueError, KeyError):
            pass
    return resolve_auto(raw)


@router.get("/adapters", response_model=list[str])
def list_adapters() -> list[str]:
    """List available model adapter names."""
    return available_adapters()


@router.get("/cache/{cache_key}", response_model=ExecutionResult)
def get_cached(
    cache_key: str,
    project_root: str = Query(..., description="Absolute path to project root"),
) -> ExecutionResult:
    """Retrieve a cached composition or execution result by key."""
    root = _resolve_project(project_root)
    result = cache_store.read(root, cache_key)
    if not result:
        raise HTTPException(status_code=404, detail=f"Cache key '{cache_key}' not found")
    return result


@router.delete("/cache/{cache_key}", response_model=dict)
def delete_cached(
    cache_key: str,
    project_root: str = Query(..., description="Absolute path to project root"),
) -> dict:
    """Delete a single cached result by key."""
    root = _resolve_project(project_root)
    path = root / "cache" / cache_key.rsplit("-", 1)[0] / f"{cache_key}.yaml"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Cache key '{cache_key}' not found")
    path.unlink()
    return {"deleted": cache_key}


@router.delete("/cache", response_model=dict)
def invalidate_pipeline_cache(
    pipeline_name: str = Query(..., description="Pipeline name to invalidate"),
    project_root: str = Query(..., description="Absolute path to project root"),
) -> dict:
    """Invalidate all cached results for a pipeline."""
    root = _resolve_project(project_root)
    count = cache_store.invalidate_pipeline(root, pipeline_name)
    return {"pipeline": pipeline_name, "invalidated": count}
