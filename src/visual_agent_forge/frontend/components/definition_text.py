"""
Visual Agent Forge - Definition files in chat answers
=====================================================
Finds an agent, task or skill file in a chat answer, bare or inside a code
fence (also one that holds fenced examples itself), so the chat can offer
to take it into its inspector. Told apart by the frontmatter: an agent
names a model, a task declares inputs or an answer format, a skill has a
description.
"""

from __future__ import annotations

import re
from typing import Any

import yaml

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
TASK_KEYS = ("input_variables", "output_format", "output_schema")


def frontmatter_at(lines: list[str], start: int) -> tuple[dict[str, Any], int] | None:
    """The mapping of a frontmatter opened by '---' at `start` and the index
    of its closing '---', if it has a name."""
    for end in range(start + 1, len(lines)):
        if lines[end].strip() == "---":
            try:
                data = yaml.safe_load("\n".join(lines[start + 1:end]))
            except yaml.YAMLError:
                return None
            return (data, end) if isinstance(data, dict) and data.get("name") else None
    return None


def kind_of(frontmatter: dict[str, Any]) -> str | None:
    if "model" in frontmatter:
        return "agent"
    if any(key in frontmatter for key in TASK_KEYS):
        return "task"
    if frontmatter.get("description"):
        return "skill"
    return None


def extract_definition(text: str) -> tuple[str, str] | None:
    """(kind, file text) of the first agent, task or skill file in an answer."""
    lines = (text or "").splitlines()
    for start, line in enumerate(lines):
        if line.strip() != "---":
            continue
        found = frontmatter_at(lines, start)
        kind = kind_of(found[0]) if found else None
        if not kind:
            continue
        end = len(lines)
        fence = _FENCE.match(lines[start - 1]) if start > 0 else None
        if fence:
            # The block's own closing fence is the last line with the same
            # marker: fenced examples inside the file close earlier ones
            marker = fence.group(1)
            closing = [i for i in range(found[1] + 1, len(lines)) if lines[i].strip() == marker]
            if closing:
                end = closing[-1]
        return kind, "\n".join(lines[start:end]).strip() + "\n"
    return None


def name_of(text: str) -> str:
    found = frontmatter_at(text.splitlines(), 0)
    return str(found[0]["name"]) if found else ""
