"""OpenAI model adapter.

Calls the OpenAI Chat Completions API using httpx.
API key is read from the OPENAI_API_KEY environment variable.

Self-contained — only depends on base adapter and config.
"""

from __future__ import annotations

import os

import httpx

from engine.adapters.base import AdapterError, join_prompts

_API_URL = "https://api.openai.com/v1/chat/completions"
_DEFAULT_SYSTEM = (
    "You are a helpful assistant. Follow the instructions given precisely."
)


class OpenAIAdapter:
    """Adapter for OpenAI GPT models."""

    name = "openai"

    def __init__(self, model: str, max_tokens: int = 2048) -> None:
        self.model = model
        self.max_tokens = max_tokens

    def call(self, prompts: list[str], system: str | None = None) -> str:
        """Send composed prompts to GPT and return the response text."""
        api_key = os.environ.get("OPENAI_API_KEY", "")
        if not api_key:
            raise AdapterError(
                "OPENAI_API_KEY environment variable is not set"
            )

        message = join_prompts(prompts)

        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system or _DEFAULT_SYSTEM},
                {"role": "user", "content": message},
            ],
        }

        try:
            response = httpx.post(
                _API_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                timeout=60.0,
            )
            if response.status_code >= 400:
                raise AdapterError(
                    f"OpenAI API error {response.status_code}: {response.text}"
                )
        except httpx.RequestError as e:
            raise AdapterError(f"OpenAI request failed: {e}") from e

        data = response.json()
        choices = data.get("choices", [])
        if not choices:
            raise AdapterError("OpenAI returned no choices")

        return choices[0]["message"]["content"]
