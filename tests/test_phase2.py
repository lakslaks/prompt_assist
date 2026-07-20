"""Phase 2 tests — composition engine and all supporting components.

Each section tests one module in isolation, then the integration
test exercises the full compose() function end-to-end.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

PROMPT_BLOCKS = Path(__file__).parent.parent / "prompt-blocks"


# ---------------------------------------------------------------------------
# Input resolver
# ---------------------------------------------------------------------------

class TestInputResolver:
    def test_resolve_json(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        result = resolve_context('{"user": "alice", "tone": "formal"}', InputFormat.json)
        assert result["user"] == "alice"

    def test_resolve_yaml(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        result = resolve_context("user: alice\ntone: formal", InputFormat.yaml)
        assert result["tone"] == "formal"

    def test_resolve_markdown_with_frontmatter(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        raw = "---\nuser: alice\n---\nThis is the body text."
        result = resolve_context(raw, InputFormat.markdown)
        assert result["user"] == "alice"
        assert result["_body"] == "This is the body text."

    def test_resolve_markdown_no_frontmatter(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        result = resolve_context("Just some text", InputFormat.markdown)
        assert result["_body"] == "Just some text"

    def test_resolve_plaintext(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        result = resolve_context("Just some text", InputFormat.plaintext)
        assert result["_body"] == "Just some text"

    def test_json_must_be_object(self) -> None:
        from engine.resolvers.input_resolver import resolve_context, InputFormat
        with pytest.raises(ValueError, match="top-level object"):
            resolve_context("[1, 2, 3]", InputFormat.json)

    def test_detect_json(self) -> None:
        from engine.resolvers.input_resolver import detect_format, InputFormat
        assert detect_format('{"key": "val"}') == InputFormat.json

    def test_detect_yaml(self) -> None:
        from engine.resolvers.input_resolver import detect_format, InputFormat
        assert detect_format("key: val\nother: 123") == InputFormat.yaml

    def test_detect_markdown(self) -> None:
        from engine.resolvers.input_resolver import detect_format, InputFormat
        assert detect_format("---\nkey: val\n---\nbody") == InputFormat.markdown

    def test_detect_plaintext(self) -> None:
        from engine.resolvers.input_resolver import detect_format, InputFormat
        assert detect_format("just a sentence") == InputFormat.plaintext

    def test_resolve_auto(self) -> None:
        from engine.resolvers.input_resolver import resolve_auto
        result = resolve_auto('{"name": "bob"}')
        assert result["name"] == "bob"


# ---------------------------------------------------------------------------
# Template renderer
# ---------------------------------------------------------------------------

class TestTemplateRenderer:
    def _vars(self, *names: str, required: bool = True):
        from engine.core.models import VariableDefinition
        return [VariableDefinition(name=n, required=required) for n in names]

    def test_simple_render(self) -> None:
        from engine.resolvers.template_renderer import render
        result = render("Hello {{name}}!", {"name": "Alice"}, self._vars("name"))
        assert result == "Hello Alice!"

    def test_multiple_slots(self) -> None:
        from engine.resolvers.template_renderer import render
        template = "{{greeting}}, {{name}}. You are {{role}}."
        context = {"greeting": "Hi", "name": "Bob", "role": "admin"}
        result = render(template, context, self._vars("greeting", "name", "role"))
        assert result == "Hi, Bob. You are admin."

    def test_uses_default_when_missing(self) -> None:
        from engine.core.models import VariableDefinition
        from engine.resolvers.template_renderer import render
        var = VariableDefinition(name="tone", required=False, default="neutral")
        result = render("Tone: {{tone}}", {}, [var])
        assert result == "Tone: neutral"

    def test_optional_missing_becomes_empty(self) -> None:
        from engine.core.models import VariableDefinition
        from engine.resolvers.template_renderer import render
        var = VariableDefinition(name="suffix", required=False)
        result = render("text{{suffix}}", {}, [var])
        assert result == "text"

    def test_required_missing_raises(self) -> None:
        from engine.resolvers.template_renderer import render
        with pytest.raises(ValueError, match="Required variable 'name' is missing"):
            render("Hello {{name}}", {}, self._vars("name"))

    def test_undefined_slot_raises(self) -> None:
        from engine.resolvers.template_renderer import render
        with pytest.raises(ValueError, match="no definition"):
            render("Hello {{ghost}}", {}, [])

    def test_list_coercion(self) -> None:
        from engine.resolvers.template_renderer import render
        result = render("Items: {{items}}", {"items": ["a", "b", "c"]}, self._vars("items"))
        assert result == "Items: a, b, c"

    def test_extract_slots(self) -> None:
        from engine.resolvers.template_renderer import extract_slots
        slots = extract_slots("Hello {{name}}, your role is {{role}}.")
        assert slots == ["name", "role"]

    def test_validate_context_ok(self) -> None:
        from engine.resolvers.template_renderer import validate_context
        from engine.core.models import VariableDefinition
        var = VariableDefinition(name="name", required=True)
        errors = validate_context({"name": "Alice"}, [var])
        assert errors == []

    def test_validate_context_missing(self) -> None:
        from engine.resolvers.template_renderer import validate_context
        from engine.core.models import VariableDefinition
        var = VariableDefinition(name="name", required=True)
        errors = validate_context({}, [var])
        assert len(errors) == 1


# ---------------------------------------------------------------------------
# Condition evaluator
# ---------------------------------------------------------------------------

class TestConditionEvaluator:
    def _cond(self, key: str, op: str, value: Any = None):
        from engine.core.models import Condition, ConditionOperator
        return Condition(context_key=key, operator=ConditionOperator(op), value=value)

    def test_eq_true(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("tone", "eq", "formal"), {"tone": "formal"})

    def test_eq_false(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert not evaluate(self._cond("tone", "eq", "formal"), {"tone": "casual"})

    def test_neq(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("tone", "neq", "formal"), {"tone": "casual"})

    def test_contains_string(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("text", "contains", "hello"), {"text": "say hello"})

    def test_contains_list(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("tags", "contains", "urgent"), {"tags": ["urgent", "review"]})

    def test_gt(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("score", "gt", 5), {"score": 10})

    def test_lt(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("score", "lt", 5), {"score": 2})

    def test_exists_true(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert evaluate(self._cond("user", "exists"), {"user": "alice"})

    def test_exists_false(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert not evaluate(self._cond("user", "exists"), {})

    def test_missing_key_returns_false(self) -> None:
        from engine.core.condition_evaluator import evaluate
        assert not evaluate(self._cond("missing", "eq", "x"), {})


# ---------------------------------------------------------------------------
# Composer — integration
# ---------------------------------------------------------------------------

def _make_pipeline(tmp_path: Path, pipeline_yaml: str) -> Path:
    """Write a pipeline yaml to a temp project and return the project root."""
    pipelines_dir = tmp_path / "pipelines"
    pipelines_dir.mkdir()
    (pipelines_dir / "test.yaml").write_text(pipeline_yaml)
    return tmp_path


class TestComposer:
    def test_linear_pipeline(self, tmp_path: Path) -> None:
        from engine.core.composer import compose
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: step1
steps:
  - id: step1
    type: prompt
    class_name: tone-adjuster
    template: formal
    next_step: null
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"content": "Hello world", "audience": "executives"}

        results = compose(pipeline, context, PROMPT_BLOCKS)
        assert len(results) == 1
        assert results[0].step_id == "step1"
        assert "Hello world" in results[0].composed_prompt
        assert "executives" in results[0].composed_prompt

    def test_two_step_linear_pipeline(self, tmp_path: Path) -> None:
        from engine.core.composer import compose
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: step1
steps:
  - id: step1
    type: prompt
    class_name: tone-adjuster
    template: formal
    next_step: step2
  - id: step2
    type: prompt
    class_name: summariser
    template: brief
    next_step: null
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"content": "Long article text here", "audience": "managers", "max_words": 50}

        results = compose(pipeline, context, PROMPT_BLOCKS)
        assert len(results) == 2
        assert results[0].class_name == "tone-adjuster"
        assert results[1].class_name == "summariser"

    def test_condition_branch_true(self, tmp_path: Path) -> None:
        from engine.core.composer import compose
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: branch
steps:
  - id: branch
    type: condition
    condition:
      context_key: tone
      operator: eq
      value: formal
    on_true: formal_step
    on_false: casual_step
  - id: formal_step
    type: prompt
    class_name: tone-adjuster
    template: formal
  - id: casual_step
    type: prompt
    class_name: tone-adjuster
    template: casual
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"tone": "formal", "content": "Test text", "audience": "general"}

        results = compose(pipeline, context, PROMPT_BLOCKS)
        assert len(results) == 1
        assert results[0].template == "formal"

    def test_condition_branch_false(self, tmp_path: Path) -> None:
        from engine.core.composer import compose
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: branch
steps:
  - id: branch
    type: condition
    condition:
      context_key: tone
      operator: eq
      value: formal
    on_true: formal_step
    on_false: casual_step
  - id: formal_step
    type: prompt
    class_name: tone-adjuster
    template: formal
  - id: casual_step
    type: prompt
    class_name: tone-adjuster
    template: casual
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"tone": "casual", "content": "Test text", "audience": "general"}

        results = compose(pipeline, context, PROMPT_BLOCKS)
        assert len(results) == 1
        assert results[0].template == "casual"

    def test_fork_step(self, tmp_path: Path) -> None:
        from engine.core.composer import compose
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: fork
steps:
  - id: fork
    type: fork
    fork_targets:
      - formal_step
      - casual_step
  - id: formal_step
    type: prompt
    class_name: tone-adjuster
    template: formal
  - id: casual_step
    type: prompt
    class_name: tone-adjuster
    template: casual
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"content": "Test text", "audience": "everyone"}

        results = compose(pipeline, context, PROMPT_BLOCKS)
        assert len(results) == 2
        templates = {r.template for r in results}
        assert templates == {"formal", "casual"}

    def test_cycle_detection(self, tmp_path: Path) -> None:
        from engine.core.composer import compose, CompositionError
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: step1
steps:
  - id: step1
    type: prompt
    class_name: tone-adjuster
    template: formal
    next_step: step2
  - id: step2
    type: prompt
    class_name: tone-adjuster
    template: casual
    next_step: step1
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")
        context = {"content": "text", "audience": "all"}

        with pytest.raises(CompositionError, match="Cycle detected"):
            compose(pipeline, context, PROMPT_BLOCKS)

    def test_missing_required_variable_raises(self, tmp_path: Path) -> None:
        from engine.core.composer import compose, CompositionError
        from engine.core.project import load_pipeline

        pipeline_yaml = """
name: test
entry: step1
steps:
  - id: step1
    type: prompt
    class_name: tone-adjuster
    template: formal
"""
        _make_pipeline(tmp_path, pipeline_yaml)
        pipeline = load_pipeline(tmp_path, "test")

        with pytest.raises((CompositionError, ValueError)):
            compose(pipeline, {}, PROMPT_BLOCKS)
