"""UI routes for the prompt class library.

Serves HTMX-driven HTML fragments and full pages.
All persistence is filesystem — reads/writes YAML and .md files directly.

Route ordering matters: /new and /save must come before /{class_name}
so FastAPI doesn't treat them as class name parameters.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from engine.core.library import load_all_classes, load_class, load_template
from engine.core.models import PromptClassMeta, VariableDefinition, VariableType
from engine.utils.config_loader import config

router = APIRouter()

_TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).parent / "templates")
)


def _render(request: Request, template: str, ctx: dict) -> HTMLResponse:
    return _TEMPLATES.TemplateResponse(request, template, ctx)


def _toast(message: str, kind: str = "success") -> dict:
    return {"HX-Trigger": json.dumps({"showToast": {"message": message, "type": kind}})}


def _meta_to_yaml_dict(meta: PromptClassMeta) -> dict:
    """Serialise meta to a plain dict safe for yaml.dump."""
    return {
        "name": meta.name,
        "description": meta.description,
        "tags": meta.tags,
        "variables": [
            {
                "name": v.name,
                "type": v.type.value,
                "description": v.description,
                "required": v.required,
                "default": v.default,
            }
            for v in meta.variables
        ],
    }


# ---------------------------------------------------------------------------
# Library index
# ---------------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def library_index(request: Request) -> HTMLResponse:
    classes = load_all_classes()
    return _render(request, "classes/index.html", {"classes": classes})


# ---------------------------------------------------------------------------
# New class form — must be before /{class_name}
# ---------------------------------------------------------------------------

@router.get("/new", response_class=HTMLResponse)
def new_class_form(request: Request) -> HTMLResponse:
    return _render(request, "classes/form.html", {
        "class_name": None,
        "meta": None,
        "templates": {},
    })


# ---------------------------------------------------------------------------
# Save new class — must be before /{class_name}
# ---------------------------------------------------------------------------

@router.post("/save", response_class=HTMLResponse)
async def save_new_class(request: Request) -> HTMLResponse:
    return await _save_class(request, class_name=None)


# ---------------------------------------------------------------------------
# Class detail
# ---------------------------------------------------------------------------

@router.get("/{class_name}", response_class=HTMLResponse)
def class_detail(request: Request, class_name: str) -> HTMLResponse:
    cls = load_class(class_name)
    templates = {t: load_template(class_name, t) for t in cls.templates}
    return _render(request, "classes/detail.html", {
        "class_name": class_name,
        "cls": cls,
        "templates": templates,
    })


# ---------------------------------------------------------------------------
# Edit class form
# ---------------------------------------------------------------------------

@router.get("/{class_name}/edit", response_class=HTMLResponse)
def edit_class_form(request: Request, class_name: str) -> HTMLResponse:
    cls = load_class(class_name)
    templates = {t: load_template(class_name, t) for t in cls.templates}
    return _render(request, "classes/form.html", {
        "class_name": class_name,
        "meta": cls.meta,
        "templates": templates,
    })


# ---------------------------------------------------------------------------
# Save existing class
# ---------------------------------------------------------------------------

@router.post("/{class_name}/save", response_class=HTMLResponse)
async def save_existing_class(request: Request, class_name: str) -> HTMLResponse:
    return await _save_class(request, class_name=class_name)


async def _save_class(request: Request, class_name: str | None) -> HTMLResponse:
    """Shared save logic for create and update."""
    form = await request.form()

    name = (form.get("name") or class_name or "").strip()
    description = str(form.get("description", ""))
    tags_raw = str(form.get("tags", ""))
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

    var_names = form.getlist("var_name")
    var_types = form.getlist("var_type")
    var_required_vals = form.getlist("var_required")

    variables = []
    for i, vname in enumerate(var_names):
        if not vname.strip():
            continue
        variables.append(VariableDefinition(
            name=vname.strip(),
            type=VariableType(var_types[i] if i < len(var_types) else "string"),
            required=i < len(var_required_vals),
        ))

    meta = PromptClassMeta(
        name=name,
        description=description,
        variables=variables,
        tags=tags,
    )

    folder = config.prompt_blocks_root / name
    folder.mkdir(parents=True, exist_ok=True)

    with open(folder / "meta.yaml", "w") as f:
        yaml.dump(_meta_to_yaml_dict(meta), f, default_flow_style=False, allow_unicode=True)

    tmpl_names = form.getlist("tmpl_name")
    tmpl_contents = form.getlist("tmpl_content")

    for tname, tcontent in zip(tmpl_names, tmpl_contents):
        tname = tname.strip()
        if not tname:
            continue
        (folder / f"{tname}.md").write_text(tcontent)

    cls = load_class(name)
    templates = {t: load_template(name, t) for t in cls.templates}

    response = _render(request, "classes/detail.html", {
        "class_name": name,
        "cls": cls,
        "templates": templates,
    })
    response.headers.update(_toast(f"'{name}' saved"))
    return response


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------

@router.delete("/{class_name}", response_class=HTMLResponse)
def delete_class(request: Request, class_name: str) -> HTMLResponse:
    folder = config.prompt_blocks_root / class_name
    if folder.exists():
        shutil.rmtree(folder)

    classes = load_all_classes()
    items_html = ""
    for name, cls in classes.items():
        count = len(cls.templates)
        items_html += (
            f'<li class="class-item"'
            f' hx-get="/ui/classes/{name}"'
            f' hx-target="#detail-pane"'
            f' hx-swap="innerHTML"'
            f' hx-on:click="document.querySelectorAll(\'.class-item\').forEach(el => el.classList.remove(\'class-item--active\')); this.classList.add(\'class-item--active\')">'
            f'<span class="class-item__name">{name}</span>'
            f'<span class="class-item__count">{count} template{"s" if count != 1 else ""}</span>'
            f"</li>"
        )

    if not items_html:
        items_html = '<li style="padding: 1.5rem 1rem; color: var(--text-muted); font-size: 0.8rem;">No classes yet.</li>'

    response = HTMLResponse(f'<ul class="class-list" id="class-list">{items_html}</ul>')
    response.headers.update(_toast(f"'{class_name}' deleted", "error"))
    return response
