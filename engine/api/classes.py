"""Prompt class API routes.

CRUD surface for prompt classes in the library.
All reads are from the filesystem — no database.
"""

from fastapi import APIRouter, HTTPException

from engine.core.library import load_all_classes, load_class, load_template
from engine.core.models import PromptClass

router = APIRouter()


@router.get("/", response_model=dict[str, PromptClass])
def list_classes() -> dict[str, PromptClass]:
    """List all prompt classes in the library."""
    return load_all_classes()


@router.get("/{class_name}", response_model=PromptClass)
def get_class(class_name: str) -> PromptClass:
    """Get a single prompt class by name."""
    try:
        return load_class(class_name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/{class_name}/templates/{template_name}")
def get_template(class_name: str, template_name: str) -> dict:
    """Get raw template content for a class + template pair."""
    try:
        content = load_template(class_name, template_name)
        return {"class_name": class_name, "template": template_name, "content": content}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
