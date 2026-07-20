#!/usr/bin/env python3
"""Prompt class meta.yaml tool.

Three modes:

  create    Create meta.yaml for a new class (fails if one already exists)
  update    Smart-update an existing meta.yaml — adds new slots, preserves existing
  validate  Assert every {{slot}} in every template is declared in meta.yaml

Update behaviour:
  Default (safe):  only adds slots that are new — never touches existing declarations
  --overwrite:     replaces the declaration of any slot found in templates

Usage:
    python meta.py create   --class-dir prompt-blocks/my-new-class
    python meta.py create   --class-dir prompt-blocks/my-new-class --dry-run

    python meta.py update   --class-dir prompt-blocks/tone-adjuster
    python meta.py update   --class-dir prompt-blocks/tone-adjuster --dry-run
    python meta.py update   --class-dir prompt-blocks/tone-adjuster --overwrite

    python meta.py validate --class-dir prompt-blocks/tone-adjuster
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

_SLOT_RE = re.compile(r"\{\{(\s*\w+\s*)\}\}")
_TEMPLATE_SUFFIXES = {".md", ".txt"}
_META_FILENAME = "meta.yaml"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _find_templates(class_dir: Path) -> list[Path]:
    return sorted(
        p for p in class_dir.iterdir()
        if p.suffix in _TEMPLATE_SUFFIXES and p.stem != "meta"
    )


def _extract_slots(template_path: Path) -> set[str]:
    text = template_path.read_text(encoding="utf-8")
    return {m.group(1).strip() for m in _SLOT_RE.finditer(text)}


def _all_slots(class_dir: Path) -> dict[str, set[str]]:
    """Return {template_stem: {slots}} for all templates in the class."""
    result = {}
    for tmpl in _find_templates(class_dir):
        result[tmpl.stem] = _extract_slots(tmpl)
    return result


def _union_slots(slot_map: dict[str, set[str]]) -> list[str]:
    return sorted({s for slots in slot_map.values() for s in slots})


def _load_meta(class_dir: Path) -> dict:
    meta_path = class_dir / _META_FILENAME
    if not meta_path.exists():
        return {}
    with open(meta_path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _default_var(name: str) -> dict:
    """Sensible defaults for a freshly discovered slot."""
    return {
        "name": name,
        "type": "text" if name in ("content", "body", "text") else "string",
        "required": True,
    }


def _write_meta(class_dir: Path, meta: dict, dry_run: bool) -> None:
    output = yaml.dump(meta, default_flow_style=False, allow_unicode=True, sort_keys=False)
    print(f"\n  meta.yaml:\n")
    for line in output.splitlines():
        print(f"    {line}")
    if dry_run:
        print("\n  Dry run — nothing written.\n")
        return
    path = class_dir / _META_FILENAME
    path.write_text(output, encoding="utf-8")
    print(f"\n  Written to {path}\n")


def _ok(msg: str)   -> None: print(f"  ✓  {msg}")
def _warn(msg: str) -> None: print(f"  ⚠  {msg}")
def _err(msg: str)  -> None: print(f"  ✗  {msg}", file=sys.stderr)


def _validate_dir(class_dir: Path) -> None:
    if not class_dir.exists():
        _err(f"folder not found: {class_dir}")
        sys.exit(1)


def _require_templates(class_dir: Path) -> list[Path]:
    templates = _find_templates(class_dir)
    if not templates:
        _err(f"no template files (.md / .txt) found in {class_dir}")
        sys.exit(1)
    return templates


# ---------------------------------------------------------------------------
# create — new class, fails if meta.yaml already exists
# ---------------------------------------------------------------------------

def cmd_create(class_dir: Path, dry_run: bool) -> None:
    """Scaffold meta.yaml for a brand new class.

    Scans any template files already present and builds variable declarations
    from their slots. Interactive prompts fill in name, description, and tags.
    Refuses to overwrite an existing meta.yaml — use update for that.
    """
    meta_path = class_dir / _META_FILENAME
    if meta_path.exists():
        _err(f"meta.yaml already exists at {meta_path}")
        _err("Use 'update' to modify it, or delete it first.")
        sys.exit(1)

    print(f"\n  Creating meta.yaml in {class_dir}\n")

    name        = input(f"  Class name [{class_dir.name}]: ").strip() or class_dir.name
    description = input("  Description: ").strip()
    tags_raw    = input("  Tags (comma-separated): ").strip()
    tags        = [t.strip() for t in tags_raw.split(",") if t.strip()]

    slot_map = _all_slots(class_dir) if class_dir.exists() else {}
    union    = _union_slots(slot_map)

    variables: list[dict] = []

    if union:
        print(f"\n  Found slots in templates: {', '.join(union)}")
        print("  Configure each (press Enter to accept defaults):\n")
        for slot in union:
            print(f"  [{slot}]")
            vtype    = input(f"    type [{'text' if slot in ('content','body','text') else 'string'}]: ").strip() \
                       or ("text" if slot in ("content", "body", "text") else "string")
            req_raw  = input("    required? [y]: ").strip().lower()
            required = req_raw not in ("n", "no", "false")
            default  = None
            if not required:
                d = input("    default (Enter for none): ").strip()
                default = d or None
            var = {"name": slot, "type": vtype, "required": required}
            if default is not None:
                var["default"] = default
            variables.append(var)
            print()
    else:
        print("  No templates found (or no {{slots}} in them) — starting with empty variables.")
        print("  Add templates first, then run: python meta.py update --class-dir <path>\n")

    meta = {"name": name, "description": description, "variables": variables, "tags": tags}
    class_dir.mkdir(parents=True, exist_ok=True)
    _write_meta(class_dir, meta, dry_run)

    if not dry_run:
        print("  Next steps:")
        print(f"    Add templates:  {class_dir}/<name>.md")
        print(f"    Validate:       python meta.py validate --class-dir {class_dir}\n")


# ---------------------------------------------------------------------------
# update — smart update of an existing meta.yaml
# ---------------------------------------------------------------------------

def cmd_update(class_dir: Path, dry_run: bool, overwrite: bool) -> None:
    """Update meta.yaml from current template slots.

    Default (safe) behaviour:
      - New slots found in templates → added with default declarations
      - Existing slot declarations → left exactly as-is (manual edits preserved)
      - Slots declared in meta but absent from all templates → warned, kept

    With --overwrite:
      - Slots found in templates → declaration replaced with fresh defaults
      - Existing slot declarations not in any template → warned, kept
    """
    _validate_dir(class_dir)
    _require_templates(class_dir)

    meta_path = class_dir / _META_FILENAME
    if not meta_path.exists():
        _err(f"meta.yaml not found in {class_dir}")
        _err("Use 'create' to make one from scratch.")
        sys.exit(1)

    print(f"\n  Updating {class_dir.name}/meta.yaml")
    if overwrite:
        print("  Mode: overwrite — existing slot declarations will be replaced\n")
    else:
        print("  Mode: safe — only new slots will be added, existing preserved\n")

    slot_map      = _all_slots(class_dir)
    union         = _union_slots(slot_map)
    existing_meta = _load_meta(class_dir)
    existing_vars = {v["name"]: v for v in existing_meta.get("variables", [])}

    # Print per-template slot summary
    for tmpl_stem, slots in slot_map.items():
        slot_list = ", ".join(sorted(slots)) if slots else "none"
        print(f"  {tmpl_stem + '.md':<30} slots: {slot_list}")
    print()

    variables: list[dict] = []
    added    : list[str]  = []
    preserved: list[str]  = []
    replaced : list[str]  = []

    for slot in union:
        if slot in existing_vars and not overwrite:
            variables.append(existing_vars[slot])
            preserved.append(slot)
        elif slot in existing_vars and overwrite:
            variables.append(_default_var(slot))
            replaced.append(slot)
        else:
            variables.append(_default_var(slot))
            added.append(slot)

    # Slots declared in meta but not in any template — keep with a warning
    ghost_slots = set(existing_vars) - set(union)
    for slot in sorted(ghost_slots):
        variables.append(existing_vars[slot])
        _warn(f"'{slot}' declared in meta but not used in any template — kept")

    # Sort variables: union order first, then ghost slots alphabetically
    union_set = set(union)
    variables = (
        [v for v in variables if v["name"] in union_set] +
        [v for v in variables if v["name"] not in union_set]
    )

    for slot in preserved: _ok(f"preserved '{slot}' (existing declaration kept)")
    for slot in replaced:  _warn(f"replaced  '{slot}' (--overwrite was set)")
    for slot in added:     _warn(f"added     '{slot}' (new — mark required/optional as needed)")

    meta = {
        "name":        existing_meta.get("name", class_dir.name),
        "description": existing_meta.get("description", ""),
        "variables":   variables,
        "tags":        existing_meta.get("tags", []),
    }

    _write_meta(class_dir, meta, dry_run)

    if added and not dry_run:
        print(f"  {len(added)} new slot(s) added with required:true and no default.")
        print("  Edit meta.yaml to set required/optional/default as needed.\n")


# ---------------------------------------------------------------------------
# validate — assert every slot is declared
# ---------------------------------------------------------------------------

def cmd_validate(class_dir: Path) -> None:
    """Assert every {{slot}} in every template is declared in meta.yaml."""
    _validate_dir(class_dir)
    _require_templates(class_dir)

    meta_path = class_dir / _META_FILENAME
    if not meta_path.exists():
        _err(f"meta.yaml not found in {class_dir}")
        print("  Run: python meta.py create --class-dir <path>")
        sys.exit(1)

    meta     = _load_meta(class_dir)
    declared = {v["name"] for v in meta.get("variables", [])}

    print(f"\n  Validating {class_dir.name}/\n")
    print(f"  Declared: {', '.join(sorted(declared)) or 'none'}\n")

    errors  : list[str] = []
    warnings: list[str] = []

    for tmpl in _find_templates(class_dir):
        slots = _extract_slots(tmpl)
        print(f"  {tmpl.name}")

        for slot in sorted(slots):
            if slot in declared:
                _ok(f"'{{slot}}' '{slot}' declared")
            else:
                _err(f"'{{{{slot}}}}' '{slot}' NOT declared in meta.yaml")
                errors.append(f"{tmpl.name}: '{slot}' undeclared")

        for slot in sorted(declared - slots):
            _warn(f"'{slot}' declared but not used in this template")
            warnings.append(f"{tmpl.name}: '{slot}' unused")

        print()

    if errors:
        print(f"  {len(errors)} error(s):\n")
        for e in errors:
            print(f"    ✗  {e}")
        print()
        sys.exit(1)

    print(f"  All slots declared. {len(warnings)} warning(s).\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="meta",
        description="meta.yaml tool — create, update, validate prompt class definitions",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # create
    cp = sub.add_parser("create", help="Create meta.yaml for a new class")
    cp.add_argument("--class-dir", type=Path, required=True)
    cp.add_argument("--dry-run", action="store_true",
                    help="Print what would be written without writing it")

    # update
    up = sub.add_parser("update", help="Smart-update an existing meta.yaml")
    up.add_argument("--class-dir", type=Path, required=True)
    up.add_argument("--dry-run", action="store_true",
                    help="Print changes without writing them")
    up.add_argument("--overwrite", action="store_true",
                    help="Replace existing slot declarations (default: preserve them)")

    # validate
    vp = sub.add_parser("validate", help="Assert every {{slot}} is declared in meta.yaml")
    vp.add_argument("--class-dir", type=Path, required=True)

    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()

    if args.command == "create":
        cmd_create(args.class_dir, args.dry_run)
    elif args.command == "update":
        cmd_update(args.class_dir, args.dry_run, args.overwrite)
    elif args.command == "validate":
        cmd_validate(args.class_dir)
