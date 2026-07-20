"""UI routes for the pipeline builder.

Serves HTMX-driven HTML fragments and full pages.
Project root is always passed as a query parameter — the engine is stateless.

Route ordering: /new and /save before /{pipeline_name}.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from engine.core import cache as cache_store
from engine.core.library import load_all_classes
from engine.core.models import PipelineDefinition
from engine.core.pipeline_writer import delete_pipeline, parse_steps_from_form, save_pipeline
from engine.core.project import load_all_pipelines, load_pipeline

router = APIRouter()

_TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).parent / "templates")
)


def _render(request: Request, template: str, ctx: dict) -> HTMLResponse:
    return _TEMPLATES.TemplateResponse(request, template, ctx)


def _toast(message: str, kind: str = "success") -> dict:
    return {"HX-Trigger": json.dumps({"showToast": {"message": message, "type": kind}})}


def _resolve_project(project_root: str) -> Path:
    return Path(project_root)


def _classes_json() -> str:
    """Serialise all prompt classes to JSON for the JS builder."""
    classes = load_all_classes()
    return json.dumps([
        {"name": name, "templates": cls.templates}
        for name, cls in classes.items()
    ])


# ---------------------------------------------------------------------------
# Pipeline index
# ---------------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def pipeline_index(request: Request, project_root: str = "") -> HTMLResponse:
    pipelines: dict[str, PipelineDefinition] = {}
    if project_root:
        root = _resolve_project(project_root)
        if root.exists():
            pipelines = load_all_pipelines(root)

    return _render(request, "pipelines/index.html", {
        "pipelines": pipelines,
        "project_root": project_root,
    })


# ---------------------------------------------------------------------------
# New pipeline form — must be before /{pipeline_name}
# ---------------------------------------------------------------------------

@router.get("/new", response_class=HTMLResponse)
def new_pipeline_form(request: Request, project_root: str = "") -> HTMLResponse:
    return _render(request, "pipelines/form.html", {
        "pipeline": None,
        "project_root": project_root,
        "classes_json": _classes_json(),
        "all_classes": load_all_classes(),
        "step_count": 0,
    })


# ---------------------------------------------------------------------------
# Save pipeline — must be before /{pipeline_name}
# ---------------------------------------------------------------------------

@router.post("/save", response_class=HTMLResponse)
async def save_pipeline_route(request: Request, project_root: str = "") -> HTMLResponse:
    form = await request.form()
    root = _resolve_project(project_root)

    name = str(form.get("pipeline_name", "")).strip()
    description = str(form.get("pipeline_description", "")).strip()

    form_data: dict[str, list[str]] = {}
    for key in ["step_id", "step_type", "step_class", "step_template", "step_next",
                "cond_key", "cond_op", "cond_val", "cond_true", "cond_false", "fork_targets"]:
        form_data[key] = form.getlist(key)

    steps = parse_steps_from_form(form_data)
    entry = steps[0].id if steps else ""

    pipeline = PipelineDefinition(
        name=name,
        description=description,
        entry=entry,
        steps=steps,
    )

    save_pipeline(root, pipeline)
    cache_store.invalidate_pipeline(root, name)

    return _build_detail_response(request, pipeline, project_root, toast=f"'{name}' saved")


# ---------------------------------------------------------------------------
# Pipeline detail
# ---------------------------------------------------------------------------

@router.get("/{pipeline_name}", response_class=HTMLResponse)
def pipeline_detail(request: Request, pipeline_name: str, project_root: str = "") -> HTMLResponse:
    root = _resolve_project(project_root)
    pipeline = load_pipeline(root, pipeline_name)
    return _build_detail_response(request, pipeline, project_root)


# ---------------------------------------------------------------------------
# Edit pipeline form
# ---------------------------------------------------------------------------

@router.get("/{pipeline_name}/edit", response_class=HTMLResponse)
def edit_pipeline_form(
    request: Request, pipeline_name: str, project_root: str = ""
) -> HTMLResponse:
    root = _resolve_project(project_root)
    pipeline = load_pipeline(root, pipeline_name)
    return _render(request, "pipelines/form.html", {
        "pipeline": pipeline,
        "project_root": project_root,
        "classes_json": _classes_json(),
        "all_classes": load_all_classes(),
        "step_count": len(pipeline.steps),
    })


# ---------------------------------------------------------------------------
# Delete pipeline
# ---------------------------------------------------------------------------

@router.delete("/{pipeline_name}", response_class=HTMLResponse)
def delete_pipeline_route(
    request: Request, pipeline_name: str, project_root: str = ""
) -> HTMLResponse:
    root = _resolve_project(project_root)
    delete_pipeline(root, pipeline_name)
    cache_store.invalidate_pipeline(root, pipeline_name)

    pipelines = load_all_pipelines(root) if root.exists() else {}
    items_html = ""
    for name, pipeline in pipelines.items():
        count = len(pipeline.steps)
        items_html += (
            f'<li class="class-item"'
            f' hx-get="/ui/pipelines/{name}?project_root={project_root}"'
            f' hx-target="#pipeline-detail"'
            f' hx-swap="innerHTML"'
            f' hx-on:click="document.querySelectorAll(\'.class-item\').forEach(el => el.classList.remove(\'class-item--active\')); this.classList.add(\'class-item--active\')">'
            f'<span class="class-item__name">{name}</span>'
            f'<span class="class-item__count">{count} step{"s" if count != 1 else ""}</span>'
            f"</li>"
        )
    if not items_html:
        items_html = '<li style="padding: 1.5rem 1rem; color: var(--text-muted); font-size: 0.8rem;">No pipelines yet.</li>'

    response = HTMLResponse(f'<ul class="class-list" id="pipeline-list">{items_html}</ul>')
    response.headers.update(_toast(f"'{pipeline_name}' deleted", "error"))
    return response


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _build_detail_response(
    request: Request,
    pipeline: PipelineDefinition,
    project_root: str,
    toast: str | None = None,
) -> HTMLResponse:
    response = _render(request, "pipelines/detail.html", {
        "pipeline": pipeline,
        "project_root": project_root,
    })
    if toast:
        response.headers.update(_toast(toast))
    return response
