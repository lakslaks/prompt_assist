"""Adapter registry.

Single lookup point: given a name (or None for the configured default),
returns a ready-to-use adapter instance.

Adding a new adapter requires only registering it here.
Self-contained — depends on adapters and config_loader.
"""

from __future__ import annotations

from engine.adapters.anthropic import AnthropicAdapter
from engine.adapters.base import AdapterError, ModelAdapter
from engine.adapters.openai import OpenAIAdapter
from engine.utils.config_loader import config


def get_adapter(name: str | None = None) -> ModelAdapter:
    """Return an adapter instance by name.

    Falls back to the configured default if name is None.
    Raises AdapterError for unknown names.
    """
    resolved = name or config.adapters.default

    if resolved == "anthropic":
        cfg = config.adapters.anthropic
        return AnthropicAdapter(model=cfg.model, max_tokens=cfg.max_tokens)

    if resolved == "openai":
        cfg = config.adapters.openai
        return OpenAIAdapter(model=cfg.model, max_tokens=cfg.max_tokens)

    raise AdapterError(
        f"Unknown adapter '{resolved}'. Available: anthropic, openai"
    )


def available_adapters() -> list[str]:
    """Return names of all registered adapters."""
    return ["anthropic", "openai"]
