"""Condition evaluator.

Evaluates context-driven branch conditions against a context dict.
Fully deterministic — no LLM involved.

Supported operators mirror the ConditionOperator enum in models.py:
  eq        context[key] == value
  neq       context[key] != value
  contains  value in context[key]  (string or list)
  gt        context[key] > value   (numeric)
  lt        context[key] < value   (numeric)
  exists    context[key] is present and not None

Self-contained — only depends on models.
"""

from __future__ import annotations

from typing import Any

from engine.core.models import Condition, ConditionOperator


def evaluate(condition: Condition, context: dict[str, Any]) -> bool:
    """Evaluate a single condition against a context dict."""
    key = condition.context_key
    op = condition.operator
    expected = condition.value

    if op == ConditionOperator.exists:
        return key in context and context[key] is not None

    if key not in context:
        return False

    actual = context[key]

    if op == ConditionOperator.eq:
        return actual == expected

    if op == ConditionOperator.neq:
        return actual != expected

    if op == ConditionOperator.contains:
        if isinstance(actual, list):
            return expected in actual
        return str(expected) in str(actual)

    if op == ConditionOperator.gt:
        return float(actual) > float(expected)

    if op == ConditionOperator.lt:
        return float(actual) < float(expected)

    raise ValueError(f"Unknown operator: {op}")
