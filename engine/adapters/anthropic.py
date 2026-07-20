"""Anthropic model adapter.

Calls the Anthropic Messages API using httpx.
API key is read from the ANTHROPIC_API_KEY environment variable.

Self-contained — only depends on base adapter and config.
"""

from __future__ import annotations

import os

import httpx

from engine.adapters.base import AdapterError, join_prompts

_API_URL = "https://api.anthropic.com/v1/messages"
_API_VERSION = "2023-06-01"
_DEFAULT_SYSTEM = (
    "You are a helpful assistant. Follow the instructions given precisely."
)


class AnthropicAdapter:
    """Adapter for Anthropic Claude models."""

    name = "anthropic"

    def __init__(self, model: str, max_tokens: int = 2048) -> None:
        self.model = model
        self.max_tokens = max_tokens

    def call(self, prompts: list[str], system: str | None = None) -> str:
        """Send composed prompts to Claude and return the response text."""
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise AdapterError(
                "ANTHROPIC_API_KEY environment variable is not set"
            )

        message = join_prompts(prompts)

        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system or _DEFAULT_SYSTEM,
            "messages": [{"role": "user", "content": message}],
        }

        try:
            response = httpx.post(
                _API_URL,
                json=payload,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": _API_VERSION,
                    "content-type": "application/json",
                },
                timeout=60.0,
            )
            if response.status_code >= 400:
                raise AdapterError(
                    f"Anthropic API error {response.status_code}: {response.text}"
                )
        except httpx.RequestError as e:
            raise AdapterError(f"Anthropic request failed: {e}") from e

        data = response.json()
        content = data.get("content", [])
        text_blocks = [b["text"] for b in content if b.get("type") == "text"]

        if not text_blocks:
            raise AdapterError("Anthropic returned no text content")

        return "\n".join(text_blocks)
