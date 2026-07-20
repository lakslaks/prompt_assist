"""Project reader.

Loads pipelines and user context from a project folder.
Project structure is fixed:

    {project_root}/
    ├── context.yaml
    ├── pipelines/
    │   └── *.yaml
    └── outputs/
        └── {pipeline_name}/
            └── {timestamp}.yaml

File references in context.yaml are resolved transparently — any string
value pointing to an existing .md/.txt/.yaml/.json file is expanded to
its contents before the context is returned.

Self-contained — only depends on models and input_resolver.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from engine.core.models import PipelineDefinition
from engine.resolvers.input_resolver import resolve_file_refs


_CONTEXT_FILENAME = "context.yaml"
_PIPELINES_DIR = "pipelines"
_OUTPUTS_DIR = "outputs"


def load_context(project_root: Path) -> dict[str, Any]:
    """Load user context from project context.yaml.

    File reference values are resolved relative to project_root.
    Returns empty dict if context.yaml does not exist.
    """
    context_path = project_root / _CONTEXT_FILENAME
    if not context_path.exists():
        return {}

    with open(context_path) as f:
        raw = yaml.safe_load(f) or {}

    return resolve_file_refs(raw, base_dir=project_root)


def _load_pipeline_from_path(p: Path) -> PipelineDefinition:
    """Load a single pipeline file — .cfg or .yaml."""
    from engine.core.pipeline_parser import parse_cfg_file

    if p.suffix == ".cfg":
        return parse_cfg_file(p)

    with open(p) as f:
        raw = yaml.safe_load(f)
    return PipelineDefinition(**raw)


def load_pipeline(project_root: Path, pipeline_name: str) -> PipelineDefinition:
    """Load a pipeline by name — checks .cfg then .yaml.

    .cfg (plain text DSL) takes priority so novice users never need
    to know YAML exists. Both formats coexist in the same folder.
    """
    pipelines_dir = project_root / _PIPELINES_DIR

    for suffix in (".cfg", ".yaml"):
        candidate = pipelines_dir / f"{pipeline_name}{suffix}"
        if candidate.exists():
            return _load_pipeline_from_path(candidate)

    raise FileNotFoundError(
        f"Pipeline '{pipeline_name}' not found in {pipelines_dir} "
        f"(looked for .cfg and .yaml)"
    )


def load_all_pipelines(project_root: Path) -> dict[str, PipelineDefinition]:
    """Load all pipelines from the project pipelines folder.

    Loads both .cfg and .yaml files. If a name exists in both formats,
    .cfg wins — same priority as load_pipeline.
    """
    pipelines_dir = project_root / _PIPELINES_DIR
    if not pipelines_dir.exists():
        return {}

    seen: dict[str, Path] = {}
    for p in sorted(pipelines_dir.iterdir()):
        if p.suffix not in (".cfg", ".yaml"):
            continue
        if p.stem not in seen or p.suffix == ".cfg":
            seen[p.stem] = p

    pipelines: dict[str, PipelineDefinition] = {}
    for name, p in sorted(seen.items()):
        try:
            pipelines[name] = _load_pipeline_from_path(p)
        except Exception:
            pass

    return pipelines


def ensure_project_structure(project_root: Path) -> None:
    """Create the fixed project folder structure if it does not exist."""
    (project_root / _PIPELINES_DIR).mkdir(parents=True, exist_ok=True)
    (project_root / _OUTPUTS_DIR).mkdir(parents=True, exist_ok=True)

    context_path = project_root / _CONTEXT_FILENAME
    if not context_path.exists():
        context_path.write_text("# Project context\n# Add your key/value context here\n")