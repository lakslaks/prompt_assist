"""Phase 1 tests — library reader, project reader, config loader.

Each test is self-contained and works against the sample prompt blocks
that ship with the engine.
"""

from pathlib import Path

import pytest

PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"
FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def test_config_loads() -> None:
    from engine.utils.config_loader import config
    assert config.engine.name == "prompt-engine"
    assert config.prompt_blocks_root.exists()


# ---------------------------------------------------------------------------
# Library reader
# ---------------------------------------------------------------------------

def test_load_all_classes() -> None:
    from engine.core.library import load_all_classes
    classes = load_all_classes(PROMPT_BLOCKS)
    assert "tone-adjuster" in classes
    assert "summariser" in classes


def test_prompt_class_has_templates() -> None:
    from engine.core.library import load_class
    cls = load_class("tone-adjuster", PROMPT_BLOCKS)
    assert "formal" in cls.templates
    assert "casual" in cls.templates


def test_prompt_class_has_variables() -> None:
    from engine.core.library import load_class
    cls = load_class("tone-adjuster", PROMPT_BLOCKS)
    var_names = [v.name for v in cls.meta.variables]
    assert "content" in var_names
    assert "audience" in var_names


def test_load_template_content() -> None:
    from engine.core.library import load_template
    content = load_template("tone-adjuster", "formal", PROMPT_BLOCKS)
    assert "{{content}}" in content
    assert "{{audience}}" in content


def test_missing_class_raises() -> None:
    from engine.core.library import load_class
    with pytest.raises(FileNotFoundError):
        load_class("does-not-exist", PROMPT_BLOCKS)


def test_missing_template_raises() -> None:
    from engine.core.library import load_template
    with pytest.raises(FileNotFoundError):
        load_template("tone-adjuster", "nonexistent", PROMPT_BLOCKS)


# ---------------------------------------------------------------------------
# Project reader
# ---------------------------------------------------------------------------

def test_ensure_project_structure(tmp_path: Path) -> None:
    from engine.core.project import ensure_project_structure
    ensure_project_structure(tmp_path)
    assert (tmp_path / "pipelines").exists()
    assert (tmp_path / "outputs").exists()
    assert (tmp_path / "context.yaml").exists()


def test_load_context_empty(tmp_path: Path) -> None:
    from engine.core.project import load_context
    result = load_context(tmp_path)
    assert result == {}


def test_load_context_with_file(tmp_path: Path) -> None:
    from engine.core.project import load_context
    (tmp_path / "context.yaml").write_text("user: alice\ntone: formal\n")
    result = load_context(tmp_path)
    assert result["user"] == "alice"
    assert result["tone"] == "formal"


def test_load_pipeline(tmp_path: Path) -> None:
    from engine.core.project import ensure_project_structure, load_pipeline
    ensure_project_structure(tmp_path)

    pipeline_yaml = """
name: test-pipeline
description: A test pipeline
entry: step1
steps:
  - id: step1
    type: prompt
    class_name: tone-adjuster
    template: formal
    next_step: null
"""
    (tmp_path / "pipelines" / "test-pipeline.yaml").write_text(pipeline_yaml)

    pipeline = load_pipeline(tmp_path, "test-pipeline")
    assert pipeline.name == "test-pipeline"
    assert pipeline.entry == "step1"
    assert pipeline.steps[0].class_name == "tone-adjuster"
