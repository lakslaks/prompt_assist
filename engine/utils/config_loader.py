"""Engine configuration loader.

Reads config.yaml, validates it, and exposes typed config values
with all paths resolved to absolutes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, field_validator


_CONFIG_PATH = Path(__file__).parent.parent.parent / "config.yaml"


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    reload: bool = True


class EngineConfig(BaseModel):
    name: str = "prompt-engine"
    version: str = "0.1.0"


class AdapterModelConfig(BaseModel):
    model: str
    max_tokens: int = 2048


class AdaptersConfig(BaseModel):
    default: str = "anthropic"
    anthropic: AdapterModelConfig = AdapterModelConfig(model="claude-sonnet-4-20250514")
    openai: AdapterModelConfig = AdapterModelConfig(model="gpt-4o")




class RateLimitConfig(BaseModel):
    requests: int = 60
    window_seconds: int = 60

class Config(BaseModel):
    engine: EngineConfig = EngineConfig()
    prompt_blocks_root: Path
    server: ServerConfig = ServerConfig()
    input_formats: list[str] = ["json", "yaml", "markdown", "plaintext"]
    adapters: AdaptersConfig = AdaptersConfig()
    rate_limit: RateLimitConfig = RateLimitConfig()

    @field_validator("prompt_blocks_root", mode="before")
    @classmethod
    def resolve_root(cls, v: Any) -> Path:
        path = Path(v)
        if not path.is_absolute():
            path = (_CONFIG_PATH.parent / path).resolve()
        return path


def load_config(config_path: Path = _CONFIG_PATH) -> Config:
    """Load and validate engine config from YAML."""
    with open(config_path) as f:
        raw = yaml.safe_load(f)
    return Config(**raw)


config = load_config()
