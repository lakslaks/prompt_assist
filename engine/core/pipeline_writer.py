"""Pipeline writer.

Saves pipeline definitions to YAML files in a project's pipelines folder.
Counterpart to project.py (reader). Self-contained — only depends on models.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from engine.core.models import (
    Condition,
    ConditionOperator,
    PipelineDefinition,
    PipelineStep,
    StepType,
)

_PIPELINES_DIR = "pipelines"


def _step_to_dict(step: PipelineStep) -> dict[str, Any]:
    """Serialise a PipelineStep to a plain dict safe for yaml.dump."""
    d: dict[str, Any] = {
        "id": step.id,
        "type": step.type.value,
    }

    if step.class_name:
        d["class_name"] = step.class_name
    if step.template:
        d["template"] = step.template
    if step.next_step:
        d["next_step"] = step.next_step
    if step.condition:
        d["condition"] = {
            "context_key": step.condition.context_key,
            "operator": step.condition.operator.value,
            "value": step.condition.value,
        }
    if step.on_true:
        d["on_true"] = step.on_true
    if step.on_false:
        d["on_false"] = step.on_false
    if step.fork_targets:
        d["fork_targets"] = step.fork_targets

    return d


def _pipeline_to_dict(pipeline: PipelineDefinition) -> dict[str, Any]:
    return {
        "name": pipeline.name,
        "description": pipeline.description,
        "entry": pipeline.entry,
        "steps": [_step_to_dict(s) for s in pipeline.steps],
    }


def save_pipeline(project_root: Path, pipeline: PipelineDefinition) -> Path:
    """Write a pipeline definition to YAML. Returns the written file path."""
    pipelines_dir = project_root / _PIPELINES_DIR
    pipelines_dir.mkdir(parents=True, exist_ok=True)

    path = pipelines_dir / f"{pipeline.name}.yaml"
    with open(path, "w") as f:
        yaml.dump(
            _pipeline_to_dict(pipeline),
            f,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )
    return path


def delete_pipeline(project_root: Path, pipeline_name: str) -> bool:
    """Delete a pipeline YAML file. Returns True if it existed."""
    path = project_root / _PIPELINES_DIR / f"{pipeline_name}.yaml"
    if path.exists():
        path.unlink()
        return True
    return False


def parse_steps_from_form(form_data: dict[str, list[str]]) -> list[PipelineStep]:
    """Parse flat form arrays into a list of PipelineStep objects.

    Form field names follow the pattern:
      step_id[], step_type[], step_class[], step_template[],
      step_next[], cond_key[], cond_op[], cond_val[],
      cond_true[], cond_false[], fork_targets[] (pipe-separated)
    """
    ids       = form_data.get("step_id", [])
    types     = form_data.get("step_type", [])
    classes   = form_data.get("step_class", [])
    templates = form_data.get("step_template", [])
    nexts     = form_data.get("step_next", [])
    cond_keys = form_data.get("cond_key", [])
    cond_ops  = form_data.get("cond_op", [])
    cond_vals = form_data.get("cond_val", [])
    cond_true = form_data.get("cond_true", [])
    cond_false= form_data.get("cond_false", [])
    fork_tgts = form_data.get("fork_targets", [])

    def _get(lst: list[str], i: int) -> str:
        return lst[i].strip() if i < len(lst) else ""

    steps = []
    for i, step_id in enumerate(ids):
        step_id = step_id.strip()
        if not step_id:
            continue

        raw_type = _get(types, i)
        step_type = StepType(raw_type) if raw_type in StepType._value2member_map_ else StepType.prompt

        condition = None
        if step_type == StepType.condition:
            key = _get(cond_keys, i)
            op  = _get(cond_ops, i)
            val = _get(cond_vals, i) or None
            if key and op:
                condition = Condition(
                    context_key=key,
                    operator=ConditionOperator(op),
                    value=val,
                )

        fork_raw = _get(fork_tgts, i)
        fork_list = [t.strip() for t in fork_raw.split("|") if t.strip()] if fork_raw else []

        steps.append(PipelineStep(
            id=step_id,
            type=step_type,
            class_name=_get(classes, i) or None,
            template=_get(templates, i) or None,
            next_step=_get(nexts, i) or None,
            condition=condition,
            on_true=_get(cond_true, i) or None,
            on_false=_get(cond_false, i) or None,
            fork_targets=fork_list,
        ))

    return steps
