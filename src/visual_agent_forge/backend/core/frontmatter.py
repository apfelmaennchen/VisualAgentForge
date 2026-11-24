"""
Visual Agent Forge - Frontmatter
================================
Splits a definition file (agents/*.md, tasks/*.md, skills/*/SKILL.md) into
its YAML frontmatter and its body. One parser for all three, so a file
that loads as an agent also loads as a task and vice versa: the
frontmatter is the block between a first line `---` and the next line
`---` (a `---` inside a YAML value or in the body does not end it).
repair_colon_values fixes the YAML mistake models make most (a plain value
with ': ' in it) where the result is unambiguous; the flow Build a flow
uses it, and reports what it quoted.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)


def frontmatter_parts(text: str) -> tuple[str, str] | None:
    """(YAML text, body) of a file, or None without frontmatter. The
    frontmatter ends at a line that is just `---`: a `---` inside a line (a
    Markdown table `| --- |` in a flow's review message) does not end it."""
    match = _FRONTMATTER.match(text)
    return (match.group(1), match.group(2)) if match else None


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


# A plain value with ': ' in it (`description: Sorts mail: todo or later`):
# quoted, it is what the writer meant. Not a value that starts like YAML
# syntax (quotes, lists, mappings, block scalars, anchors, comments)
_COLON_VALUE = re.compile(
    r"^(?P<lead>[ \t]*(?:-[ \t]+)?)(?P<key>[A-Za-z_][\w-]*):[ \t]+(?P<value>[^\s\"'\[\]{}|>&*!%@`#][^\n]*?: [^\n]*?)[ \t]*$")
_BLOCK_SCALAR = re.compile(r"^(?P<indent>[ \t]*)(?:-[ \t]+)?[A-Za-z_][\w-]*:[ \t]*[|>][+-]?[ \t]*$")


def quote_colon_values(yaml_text: str) -> tuple[str, list[str]]:
    """The YAML with every plain value that contains ': ' in double quotes,
    and the keys it quoted; lines inside a block scalar (`|`, `>`) stay."""
    lines, quoted, block_indent = yaml_text.split("\n"), [], None
    for index, line in enumerate(lines):
        indent = len(line) - len(line.lstrip())
        if block_indent is not None and (not line.strip() or indent > block_indent):
            continue
        block_indent = None
        if _BLOCK_SCALAR.match(line):
            block_indent = indent
            continue
        found = _COLON_VALUE.match(line)
        if found:
            value = found.group("value").replace("\\", "\\\\").replace('"', '\\"')
            lines[index] = f'{found.group("lead")}{found.group("key")}: "{value}"'
            quoted.append(found.group("key"))
    return "\n".join(lines), quoted


def repair_colon_values(yaml_text: str) -> tuple[str, list[str]] | None:
    """(repaired YAML, quoted keys) when the YAML does not load and quoting
    its values with ': ' makes it load; else None (nothing to repair, or a
    mistake of another kind)."""
    try:
        yaml.safe_load(yaml_text)
        return None
    except yaml.YAMLError:
        pass
    repaired, quoted = quote_colon_values(yaml_text)
    if not quoted:
        return None
    try:
        yaml.safe_load(repaired)
    except yaml.YAMLError:
        return None
    return repaired, quoted


def duplicate_keys(yaml_text: str) -> list[str]:
    """Keys written twice in one mapping, as paths ('triggers[0].watch.every').
    YAML keeps the last silently: with different values the upper one is
    lost unseen. Empty when the text does not parse (that error is reported
    elsewhere)."""
    try:
        root = yaml.compose(yaml_text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return []
    found: list[str] = []

    def walk(node: yaml.Node, path: str) -> None:
        if isinstance(node, yaml.MappingNode):
            seen: set[str] = set()
            for key_node, value_node in node.value:
                key = str(key_node.value)
                where = f"{path}.{key}" if path else key
                if key in seen:
                    found.append(where)
                seen.add(key)
                walk(value_node, where)
        elif isinstance(node, yaml.SequenceNode):
            for index, item in enumerate(node.value):
                walk(item, f"{path}[{index}]")

    if root is not None:
        walk(root, "")
    return found
