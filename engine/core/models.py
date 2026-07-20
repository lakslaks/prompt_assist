"""Core data models for the prompt engine.

All persistence is YAML/file based. These models define the schema
and provide validation for what lives on disk.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class InputFormat(str, Enum):
    json = "json"
    yaml = "yaml"
    markdown = "markdown"
    plaintext = "plaintext"


class VariableType(str, Enum):
    string = "string"
    text = "text"
    number = "number"
    boolean = "boolean"
    list = "list"


class ConditionOperator(str, Enum):
    eq = "eq"
    neq = "neq"
    contains = "contains"
    gt = "gt"
    lt = "lt"
    exists = "exists"


class StepType(str, Enum):
    prompt = "prompt"
    condition = "condition"
    fork = "fork"


# ---------------------------------------------------------------------------
# Prompt Class models
# ---------------------------------------------------------------------------

class VariableDefinition(BaseModel):
    """A single variable slot declared in a prompt class."""

    name: str
    type: VariableType = VariableType.string
    description: str = ""
    required: bool = True
    default: Any = None


class PromptClassMeta(BaseModel):
    """Contents of meta.yaml for a prompt class folder."""

    name: str
    description: str = ""
    variables: list[VariableDefinition] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class PromptClass(BaseModel):
    """A resolved prompt class with its available templates."""

    meta: PromptClassMeta
    templates: list[str] = Field(default_factory=list)
    folder_path: Path


# ---------------------------------------------------------------------------
# Pipeline models
# ---------------------------------------------------------------------------

class Condition(BaseModel):
    """A context-driven branch condition. Fully deterministic — no LLM needed."""

    context_key: str
    operator: ConditionOperator
    value: Any = None


class PipelineStep(BaseModel):
    """A single step in a pipeline."""

    id: str
    type: StepType = StepType.prompt
    class_name: str | None = None
    template: str | None = None
    condition: Condition | None = None
    on_true: str | None = None
    on_false: str | None = None
    fork_targets: list[str] = Field(default_factory=list)
    next_step: str | None = None


class PipelineDefinition(BaseModel):
    """Contents of a pipeline YAML file."""

    name: str
    description: str = ""
    entry: str
    steps: list[PipelineStep] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Execution models
# ---------------------------------------------------------------------------

class ExecutionRequest(BaseModel):
    """Payload to compose or execute a pipeline."""

    model_config = {"protected_namespaces": ()}

    pipeline_name: str
    context: dict[str, Any] = Field(default_factory=dict)
    call_model: bool = False
    model_adapter: str | None = None


class ComposedStep(BaseModel):
    """A single resolved step after composition."""

    step_id: str
    class_name: str
    template: str
    composed_prompt: str


class ExecutionResult(BaseModel):
    """Output of a compose or execute run."""

    model_config = {"protected_namespaces": ()}

    pipeline_name: str
    context: dict[str, Any]
    steps: list[ComposedStep] = Field(default_factory=list)
    model_response: str | None = None
    cache_key: str | None = None
    called_model: bool = False
