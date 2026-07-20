"""Pipeline API routes.

CRUD surface for pipeline definitions within a project.
Project root is passed as a query parameter — the engine
is stateless with respect to which project is active.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from engine.core.models import PipelineDefinition
from engine.core.project import load_all_pipelines, load_pipeline

router = APIRouter()


def _resolve_project(project_root: str) -> Path:
    path = Path(project_root)
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"Project root not found: {path}")
    return path


@router.get("/", response_model=dict[str, PipelineDefinition])
def list_pipelines(
    project_root: str = Query(..., description="Absolute path to project root")
) -> dict[str, PipelineDefinition]:
    """List all pipelines in a project."""
    return load_all_pipelines(_resolve_project(project_root))


@router.get("/{pipeline_name}", response_model=PipelineDefinition)
def get_pipeline(
    pipeline_name: str,
    project_root: str = Query(..., description="Absolute path to project root"),
) -> PipelineDefinition:
    """Get a single pipeline definition by name."""
    try:
        return load_pipeline(_resolve_project(project_root), pipeline_name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
