"""Input resolver.

Normalises user context from JSON, YAML, markdown, or plaintext
into a flat dict[str, Any] for variable injection.

Rules:
- JSON / YAML  → parsed directly, must be a mapping at the top level
- Markdown     → frontmatter (if present) parsed as YAML; body stored
                 under the key ``_body``
- Plaintext    → stored under the key ``_body``

File reference resolution:
- Any string value in the context that points to an existing file
  with a recognised suffix is expanded transparently:
    .md / .txt  → file read as plain text string
    .yaml       → parsed with yaml.safe_load, coerced to string if not a dict
    .json       → parsed with json.loads, coerced to string if not a dict
- Resolution is relative to an optional base_dir (the project root).
- Non-matching values pass through untouched.

Self-contained — no dependencies on other engine modules.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from engine.core.models import InputFormat

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)", re.DOTALL)
_FILE_SUFFIXES = {".md", ".txt", ".yaml", ".json"}


# ---------------------------------------------------------------------------
# Format resolvers
# ---------------------------------------------------------------------------

def _resolve_json(raw: str) -> dict[str, Any]:
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON context must be a top-level object")
    return parsed


def _resolve_yaml(raw: str) -> dict[str, Any]:
    parsed = yaml.safe_load(raw)
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError("YAML context must be a top-level mapping")
    return parsed


def _resolve_markdown(raw: str) -> dict[str, Any]:
    match = _FRONTMATTER_RE.match(raw)
    if match:
        front, body = match.group(1), match.group(2).strip()
        context = _resolve_yaml(front)
        context["_body"] = body
        return context
    return {"_body": raw.strip()}


def _resolve_plaintext(raw: str) -> dict[str, Any]:
    return {"_body": raw.strip()}


_RESOLVERS = {
    InputFormat.json: _resolve_json,
    InputFormat.yaml: _resolve_yaml,
    InputFormat.markdown: _resolve_markdown,
    InputFormat.plaintext: _resolve_plaintext,
}


def resolve_context(raw: str, fmt: InputFormat) -> dict[str, Any]:
    """Resolve raw user input into a context dict.

    Raises ValueError for malformed input.
    """
    resolver = _RESOLVERS[fmt]
    return resolver(raw)


def detect_format(raw: str) -> InputFormat:
    """Heuristically detect the format of a raw string.

    Order of checks: JSON brace → YAML frontmatter → YAML mapping → plaintext.
    """
    stripped = raw.strip()

    if stripped.startswith("{") or stripped.startswith("["):
        return InputFormat.json

    if stripped.startswith("---"):
        return InputFormat.markdown

    try:
        parsed = yaml.safe_load(stripped)
        if isinstance(parsed, dict):
            return InputFormat.yaml
    except yaml.YAMLError:
        pass

    return InputFormat.plaintext


def resolve_auto(raw: str) -> dict[str, Any]:
    """Detect format and resolve in one step."""
    fmt = detect_format(raw)
    return resolve_context(raw, fmt)


# ---------------------------------------------------------------------------
# File reference resolver
# ---------------------------------------------------------------------------

def _resolve_file_value(path: Path) -> Any:
    """Read a file and return its contents as a string or parsed dict.

    .md / .txt  → raw text string
    .yaml       → parsed dict (or raw text if not a mapping)
    .json       → parsed dict (or raw text if not a mapping)
    """
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")

    if suffix in (".md", ".txt"):
        return text

    if suffix == ".yaml":
        parsed = yaml.safe_load(text)
        return parsed if isinstance(parsed, dict) else text

    if suffix == ".json":
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else text
        except json.JSONDecodeError:
            return text

    return text


def _candidate_path(value: str, base_dir: Path | None) -> Path | None:
    """Return a resolved Path if value looks like a file ref, else None.

    Checks:
    1. The value has a recognised file suffix
    2. The path exists — either as absolute or relative to base_dir
    """
    p = Path(value)

    if p.suffix.lower() not in _FILE_SUFFIXES:
        return None

    if p.is_absolute() and p.exists():
        return p

    if base_dir is not None:
        candidate = (base_dir / p).resolve()
        if candidate.exists():
            return candidate

    if p.exists():
        return p.resolve()

    return None


def resolve_file_refs(
    context: dict[str, Any],
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Walk a context dict and expand any string values that are file paths.

    Transparent — only string values are inspected. Non-string values,
    unrecognised suffixes, and paths that don't exist pass through untouched.

    Args:
        context:  The context dict to process.
        base_dir: Directory used to resolve relative paths (typically the
                  project root). Falls back to cwd if None.
    """
    resolved: dict[str, Any] = {}

    for key, value in context.items():
        if not isinstance(value, str):
            resolved[key] = value
            continue

        path = _candidate_path(value, base_dir)
        if path is not None:
            resolved[key] = _resolve_file_value(path)
        else:
            resolved[key] = value

    return resolved
