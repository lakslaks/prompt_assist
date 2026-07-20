#!/usr/bin/env python3
"""Compose a pipeline from the command line.

Usage:
    python compose.py --pipeline sample
    python compose.py --pipeline sample --context my_context.yaml
    python compose.py --pipeline sample --project C:/UserData/Projects/prompter
    python compose.py --pipeline sample --context ctx.yaml --project C:/other/project

Arguments:
    --pipeline   Name of the pipeline to compose (required)
    --project    Path to the project root (default: ./my-project)
    --context    Path to a YAML/JSON context file (default: project context.yaml)
    --out        Write composed output to a file instead of stdout
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


_DEFAULT_PROJECT = Path(__file__).parent / "my-project"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="compose",
        description="Compose a prompt-engine pipeline without starting the server.",
    )
    parser.add_argument(
        "--pipeline",
        required=True,
        help="Pipeline name (matches pipelines/<name>.yaml in the project)",
    )
    parser.add_argument(
        "--project",
        type=Path,
        default=_DEFAULT_PROJECT,
        help=f"Project root directory (default: {_DEFAULT_PROJECT})",
    )
    parser.add_argument(
        "--context",
        type=Path,
        default=None,
        help=(
            "Path to a YAML or JSON context file. "
            "If omitted, uses <project>/context.yaml"
        ),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write output to this file instead of stdout",
    )
    return parser.parse_args()


def _load_extra_context(path: Path) -> dict:
    """Load context from a YAML or JSON file."""
    import yaml

    with open(path) as f:
        raw = f.read()

    from engine.resolvers.input_resolver import resolve_auto
    return resolve_auto(raw)


def _render_output(steps: list) -> str:
    lines = []
    for i, step in enumerate(steps, 1):
        lines.append(f"{'=' * 60}")
        lines.append(f"Step {i} — {step.class_name} / {step.template}")
        lines.append(f"{'=' * 60}")
        lines.append(step.composed_prompt)
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    args = _parse_args()

    if not args.project.exists():
        print(f"Error: project root not found: {args.project}", file=sys.stderr)
        print("Create the folder or pass --project <path>", file=sys.stderr)
        sys.exit(1)

    from engine.core.composer import compose, CompositionError
    from engine.core.project import load_pipeline, load_context
    from engine.utils.config_loader import config

    file_context = load_context(args.project)

    extra_context: dict = {}
    if args.context:
        if not args.context.exists():
            print(f"Error: context file not found: {args.context}", file=sys.stderr)
            sys.exit(1)
        extra_context = _load_extra_context(args.context)

    merged_context = {**file_context, **extra_context}

    try:
        pipeline = load_pipeline(args.project, args.pipeline)
    except FileNotFoundError:
        print(
            f"Error: pipeline '{args.pipeline}' not found in {args.project / 'pipelines'}",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        steps = compose(pipeline, merged_context, config.prompt_blocks_root)
    except (CompositionError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    output = _render_output(steps)

    if args.out:
        args.out.write_text(output, encoding="utf-8")
        print(f"Written to {args.out}")
    else:
        print(output)


if __name__ == "__main__":
    main()
