"""Plain text pipeline parser (.cfg format).

Parses a simple linear pipeline DSL designed for users unfamiliar
with YAML. One step per line, comments with #.

Format:
    # This is a comment
    tone-adjuster/formal          # anonymous step — id auto-assigned (step1, step2 ...)
    step2: summariser/brief       # named step    — id is "step2"
    final: domain/formal          # named step    — id is "final"

Rules:
    - Blank lines and lines starting with # are ignored
    - A line with ":" is a named step:  <id>: <class>/<template>
    - A line without ":" is anonymous:  <class>/<template>
    - Anonymous steps get ids step1, step2, ... in order
    - next_step is auto-wired: each step points to the one below it
    - Pipeline name is inferred from the filename stem
    - class/template must be separated by "/"

TODO: branching support
    Condition syntax (proposed):  ?<context_key>==<value>: <class>/<template> | <class>/<template>
    Fork syntax (proposed):       +: <class>/<template>, <class>/<template>
    These are linear-only for now — add branching in a future pass.

Self-contained — only depends on models.
"""

from __future__ import annotations

from pathlib import Path

from engine.core.models import PipelineDefinition, PipelineStep, StepType


def _auto_id(counter: list[int]) -> str:
    """Return the next auto-assigned step id and increment counter."""
    counter[0] += 1
    return f"step{counter[0]}"


def _parse_step_body(body: str, source_line: int) -> tuple[str, str]:
    """Parse 'class/template' into (class_name, template).

    Raises ValueError with a clear message on bad format.
    """
    body = body.strip()
    if "/" not in body:
        raise ValueError(
            f"Line {source_line}: expected 'class/template', got '{body}'"
        )
    parts = body.split("/", 1)
    class_name = parts[0].strip()
    template   = parts[1].strip()
    if not class_name or not template:
        raise ValueError(
            f"Line {source_line}: class and template must both be non-empty in '{body}'"
        )
    return class_name, template


def parse_cfg(text: str, name: str) -> PipelineDefinition:
    """Parse a .cfg pipeline text into a PipelineDefinition.

    Args:
        text: Raw file contents.
        name: Pipeline name (typically the filename stem).
    """
    raw_steps: list[tuple[str | None, str, str]] = []  # (id_or_none, class, template)
    counter = [0]

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue

        if ":" in line:
            id_part, body = line.split(":", 1)
            step_id   = id_part.strip()
            class_name, template = _parse_step_body(body, lineno)
        else:
            step_id   = None
            class_name, template = _parse_step_body(line, lineno)

        raw_steps.append((step_id, class_name, template))

    if not raw_steps:
        raise ValueError(f"Pipeline '{name}' has no steps")

    resolved: list[tuple[str, str, str]] = []
    for step_id, class_name, template in raw_steps:
        if step_id is None:
            step_id = _auto_id(counter)
        resolved.append((step_id, class_name, template))

    steps: list[PipelineStep] = []
    for i, (step_id, class_name, template) in enumerate(resolved):
        next_step = resolved[i + 1][0] if i + 1 < len(resolved) else None
        steps.append(PipelineStep(
            id=step_id,
            type=StepType.prompt,
            class_name=class_name,
            template=template,
            next_step=next_step,
        ))

    return PipelineDefinition(
        name=name,
        entry=steps[0].id,
        steps=steps,
    )


def parse_cfg_file(path: Path) -> PipelineDefinition:
    """Load and parse a .cfg pipeline file."""
    text = path.read_text(encoding="utf-8")
    return parse_cfg(text, name=path.stem)
