"""Prompt class library reader.

Scans the prompt_blocks_root folder and loads all prompt classes.
Each subfolder is a prompt class. Each class has a meta.yaml and
one or more template files (.md, .txt).

Self-contained — only depends on models and config_loader.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from engine.core.models import PromptClass, PromptClassMeta
from engine.utils.config_loader import config

_TEMPLATE_SUFFIXES = {".md", ".txt"}
_META_FILENAME = "meta.yaml"


def _load_class_from_folder(folder: Path) -> PromptClass | None:
    """Load a single prompt class from a folder.

    Returns None if the folder is not a valid prompt class.
    """
    meta_path = folder / _META_FILENAME
    if not meta_path.exists():
        return None

    with open(meta_path) as f:
        raw = yaml.safe_load(f)

    meta = PromptClassMeta(**raw)

    templates = [
        p.stem
        for p in sorted(folder.iterdir())
        if p.suffix in _TEMPLATE_SUFFIXES and p.stem != "meta"
    ]

    return PromptClass(meta=meta, templates=templates, folder_path=folder)


def load_all_classes(root: Path | None = None) -> dict[str, PromptClass]:
    """Load all prompt classes from the prompt blocks root.

    Returns a dict keyed by class folder name.
    """
    root = root or config.prompt_blocks_root
    if not root.exists():
        return {}

    classes: dict[str, PromptClass] = {}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        prompt_class = _load_class_from_folder(folder)
        if prompt_class:
            classes[folder.name] = prompt_class

    return classes


def load_class(class_name: str, root: Path | None = None) -> PromptClass:
    """Load a single prompt class by name.

    Raises FileNotFoundError if not found.
    """
    root = root or config.prompt_blocks_root
    folder = root / class_name
    if not folder.exists():
        raise FileNotFoundError(f"Prompt class '{class_name}' not found at {folder}")

    prompt_class = _load_class_from_folder(folder)
    if not prompt_class:
        raise ValueError(f"Folder '{folder}' is missing meta.yaml")

    return prompt_class


def load_template(class_name: str, template_name: str, root: Path | None = None) -> str:
    """Load raw template content for a class + template pair."""
    root = root or config.prompt_blocks_root
    folder = root / class_name

    for suffix in _TEMPLATE_SUFFIXES:
        path = folder / f"{template_name}{suffix}"
        if path.exists():
            return path.read_text()

    raise FileNotFoundError(
        f"Template '{template_name}' not found in class '{class_name}'"
    )
