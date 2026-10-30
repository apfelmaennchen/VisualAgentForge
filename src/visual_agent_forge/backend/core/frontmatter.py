"""
Visual Agent Forge - Frontmatter
================================
Splits a definition file (agents/*.md, tasks/*.md, skills/*/SKILL.md) into
its YAML frontmatter and its body. One parser for all three, so a file
that loads as an agent also loads as a task and vice versa: the
frontmatter is the block between a first line `---` and the next line
`---` (a `---` inside a YAML value or in the body does not end it).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)


def split_frontmatter(text: str, source: Path | str) -> tuple[dict[str, Any], str]:
    """(frontmatter, body); ValueError names `source` if there is none or
    it is not a mapping."""
    match = _FRONTMATTER.match(text)
    if not match:
        raise ValueError(f"{source}: missing YAML frontmatter (--- ... ---).")
    try:
        frontmatter = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as err:
        raise ValueError(f"{source}: the frontmatter is not valid YAML: {err}{yaml_hint(err)}") from err
    if not isinstance(frontmatter, dict):
        raise ValueError(f"{source}: the frontmatter must be a mapping (key: value).")
    return frontmatter, match.group(2)


def yaml_hint(err: Exception) -> str:
    """What to do about the YAML mistake models (and people) make most: a
    plain value with ': ' in it, e.g. a description."""
    if "mapping values are not allowed" in str(err):
        return "\nHint: a value that contains ': ' must be in quotes (description: \"Sorts mail: todo or later\")."
    return ""


def read_frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    return split_frontmatter(path.read_text(encoding="utf-8"), path)
