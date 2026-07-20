"""Model adapter interface.

All adapters satisfy this protocol. Each adapter:
- Takes a list of composed prompt strings (one per pipeline step)
- Concatenates them into a single user message
- Calls the underlying model
- Returns the raw text response

The adapter is intentionally simple — it does not own prompt
formatting, system prompts, or multi-turn history. Those concerns
belong to the pipeline and templates.

Self-contained — no dependencies on other engine modules.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class ModelAdapter(Protocol):
    """Protocol every model adapter must implement."""

    name: str

    def call(self, prompts: list[str], system: str | None = None) -> str:
        """Send prompts to the model and return the response text.

        Args:
            prompts: One composed prompt string per pipeline step.
            system: Optional system prompt. If None, adapter uses its default.
        """
        ...


class AdapterError(Exception):
    """Raised when a model adapter call fails."""


def join_prompts(prompts: list[str]) -> str:
    """Concatenate multiple step prompts into a single message.

    Steps are separated by a clear divider so the model sees
    each step's intent distinctly.
    """
    if len(prompts) == 1:
        return prompts[0]

    parts = []
    for i, prompt in enumerate(prompts, 1):
        parts.append(f"[Step {i}]\n{prompt.strip()}")

    return "\n\n---\n\n".join(parts)
