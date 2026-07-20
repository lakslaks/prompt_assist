"""Template renderer.

Resolves {{variable_name}} slots in a template string against
a context dict. Intentionally simple and deterministic.

Design decisions:
- Double-brace syntax avoids collision with Jinja2
- Missing required variables raise; missing optional variables
  are replaced with their declared default or left as-is
- No logic inside templates — conditions live in the pipeline,
  not in the template text

Self-contained — only depends on models.
"""

from __future__ import annotations

import re
from typing import Any

from engine.core.models import VariableDefinition

_SLOT_RE = re.compile(r"\{\{(\s*\w+\s*)\}\}")


def _coerce(value: Any) -> str:
    """Coerce any context value to a string for injection."""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def render(
    template: str,
    context: dict[str, Any],
    variable_defs: list[VariableDefinition],
) -> str:
    """Render a template by injecting context values into {{slots}}.

    Raises ValueError if a required variable is missing from context
    and has no declared default.
    """
    var_map = {v.name: v for v in variable_defs}

    def _replace(match: re.Match) -> str:
        key = match.group(1).strip()

        if key in context:
            return _coerce(context[key])

        if key in var_map:
            var = var_map[key]
            if var.default is not None:
                return _coerce(var.default)
            if not var.required:
                return ""
            raise ValueError(
                f"Required variable '{key}' is missing from context"
            )

        raise ValueError(
            f"Variable '{key}' has no definition in the prompt class meta"
        )

    return _SLOT_RE.sub(_replace, template)


def extract_slots(template: str) -> list[str]:
    """Return all variable names declared in a template."""
    return [m.group(1).strip() for m in _SLOT_RE.finditer(template)]


def validate_context(
    context: dict[str, Any],
    variable_defs: list[VariableDefinition],
) -> list[str]:
    """Return a list of error messages for missing required variables.

    Empty list means context is valid.
    """
    errors: list[str] = []
    for var in variable_defs:
        if var.required and var.name not in context and var.default is None:
            errors.append(f"Required variable '{var.name}' missing from context")
    return errors
