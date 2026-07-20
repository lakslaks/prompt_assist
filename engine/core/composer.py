"""Composition engine.

Pure deterministic function: pipeline + context → list of composed prompts.
No model calls, no side effects, fully cacheable.

Traversal rules:
  prompt     → render template, advance to next_step
  condition  → evaluate against context, branch to on_true or on_false
  fork       → traverse all fork_targets in order, collect results

Cycle detection is enforced via a visited-step set.

Self-contained — depends on library, condition_evaluator, template_renderer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from engine.core.condition_evaluator import evaluate
from engine.core.library import load_class, load_template
from engine.core.models import (
    ComposedStep,
    PipelineDefinition,
    PipelineStep,
    StepType,
)
from engine.resolvers.template_renderer import render

_MAX_STEPS = 100


class CompositionError(Exception):
    """Raised when the pipeline cannot be composed."""


def _step_map(pipeline: PipelineDefinition) -> dict[str, PipelineStep]:
    return {step.id: step for step in pipeline.steps}


def _compose_prompt_step(
    step: PipelineStep,
    context: dict[str, Any],
    library_root: Path,
) -> ComposedStep:
    """Render a single prompt step against context."""
    if not step.class_name or not step.template:
        raise CompositionError(
            f"Step '{step.id}' of type prompt must have class_name and template"
        )

    prompt_class = load_class(step.class_name, library_root)
    raw_template = load_template(step.class_name, step.template, library_root)
    composed = render(raw_template, context, prompt_class.meta.variables)

    return ComposedStep(
        step_id=step.id,
        class_name=step.class_name,
        template=step.template,
        composed_prompt=composed,
    )


def _traverse(
    step_id: str,
    steps: dict[str, PipelineStep],
    context: dict[str, Any],
    library_root: Path,
    visited: set[str],
) -> list[ComposedStep]:
    """Recursively traverse the pipeline from step_id, returning composed steps."""
    if step_id in visited:
        raise CompositionError(f"Cycle detected at step '{step_id}'")

    if len(visited) >= _MAX_STEPS:
        raise CompositionError(f"Pipeline exceeded maximum step limit of {_MAX_STEPS}")

    if step_id not in steps:
        raise CompositionError(f"Step '{step_id}' referenced but not defined")

    visited = visited | {step_id}
    step = steps[step_id]
    results: list[ComposedStep] = []

    if step.type == StepType.prompt:
        results.append(_compose_prompt_step(step, context, library_root))
        if step.next_step:
            results.extend(_traverse(step.next_step, steps, context, library_root, visited))

    elif step.type == StepType.condition:
        if not step.condition:
            raise CompositionError(f"Condition step '{step.id}' has no condition defined")

        branch = step.on_true if evaluate(step.condition, context) else step.on_false
        if branch:
            results.extend(_traverse(branch, steps, context, library_root, visited))

    elif step.type == StepType.fork:
        if not step.fork_targets:
            raise CompositionError(f"Fork step '{step.id}' has no fork_targets")

        for target in step.fork_targets:
            results.extend(_traverse(target, steps, context, library_root, visited))

        if step.next_step:
            results.extend(_traverse(step.next_step, steps, context, library_root, visited))

    else:
        raise CompositionError(f"Unknown step type '{step.type}' at step '{step.id}'")

    return results


def compose(
    pipeline: PipelineDefinition,
    context: dict[str, Any],
    library_root: Path,
) -> list[ComposedStep]:
    """Compose a pipeline against context into a list of rendered prompt steps.

    Pure function — same inputs always produce the same output.
    Raises CompositionError on invalid pipeline structure or missing variables.
    """
    steps = _step_map(pipeline)

    if pipeline.entry not in steps:
        raise CompositionError(
            f"Entry step '{pipeline.entry}' not found in pipeline '{pipeline.name}'"
        )

    return _traverse(pipeline.entry, steps, context, library_root, visited=set())
