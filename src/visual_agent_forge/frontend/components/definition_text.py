"""
Visual Agent Forge - Definition files in chat answers
=====================================================
Finds agent, task, skill and flow files in a chat answer, bare or inside a
code fence (also one that holds fenced examples itself), so the chat can
offer to take each into its editor. Told apart by the frontmatter: a flow
has steps, an agent names a model, a task declares inputs or an answer
format, a skill has a description. A frontmatter that is not valid YAML
(a model's `description: Sorts mail: todo or later`) is told apart by its
top-level keys, so the file is still offered and its editor or the flow
check names the mistake.
"""

from __future__ import annotations

import json
import re
from typing import Any

import yaml

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_TOP_KEY = re.compile(r"^([A-Za-z_]\w*):[ \t]*(.*?)[ \t]*$")
TASK_KEYS = ("input_variables", "output_format", "output_schema")


def frontmatter_at(lines: list[str], start: int) -> tuple[dict[str, Any], int] | None:
    """The mapping of a frontmatter opened by '---' at `start` and the index
    of its closing '---', if it has a name."""
    for end in range(start + 1, len(lines)):
        if lines[end].strip() == "---":
            try:
                data = yaml.safe_load("\n".join(lines[start + 1:end]))
            except yaml.YAMLError:
                data = _top_level_keys(lines[start + 1:end])
            return (data, end) if isinstance(data, dict) and data.get("name") else None
    return None


def _top_level_keys(lines: list[str]) -> dict[str, str]:
    """The top-level keys of a frontmatter YAML cannot read, with the text
    after them (unquoted): enough to tell its kind and name."""
    keys: dict[str, str] = {}
    for line in lines:
        found = _TOP_KEY.match(line)
        if found:
            keys[found.group(1)] = found.group(2).strip("'\"") or "…"
    return keys


def kind_of(frontmatter: dict[str, Any]) -> str | None:
    if "steps" in frontmatter:
        return "flow"
    if "model" in frontmatter:
        return "agent"
    if any(key in frontmatter for key in TASK_KEYS):
        return "task"
    if frontmatter.get("description"):
        return "skill"
    return None


def _definition_at(lines: list[str], start: int) -> tuple[str, int] | None:
    """(kind, closing index of its frontmatter) of a definition whose
    frontmatter opens at `start`."""
    if lines[start].strip() != "---":
        return None
    found = frontmatter_at(lines, start)
    kind = kind_of(found[0]) if found else None
    return (kind, found[1]) if kind else None


def _next_fenced_definition(lines: list[str], begin: int, marker: str) -> int:
    """Index of the next fence line with `marker` that opens a definition,
    or len(lines). Fenced examples inside a file use a shorter fence than
    the file's own (four backticks), so they do not count."""
    for i in range(begin, len(lines) - 1):
        fence = _FENCE.match(lines[i])
        if fence and fence.group(1) == marker and _definition_at(lines, i + 1):
            return i
    return len(lines)


def extract_definitions(text: str) -> list[tuple[str, str]]:
    """(kind, file text) of every agent, task, skill or flow file in an
    answer, in order (e.g. a flow and the task it needs)."""
    lines = (text or "").splitlines()
    found: list[tuple[str, str]] = []
    start = 0
    while start < len(lines):
        definition = _definition_at(lines, start)
        if not definition:
            start += 1
            continue
        kind, fm_end = definition
        fence = _FENCE.match(lines[start - 1]) if start > 0 else None
        marker = fence.group(1) if fence else None
        # A bare file (no fence) runs to the end of the answer
        limit = _next_fenced_definition(lines, fm_end + 1, marker) if marker else len(lines)
        end = limit
        if marker:
            # The block's own closing fence is the last line with the same
            # marker before the next file: fenced examples inside the file
            # close earlier ones
            closing = [i for i in range(fm_end + 1, limit) if lines[i].strip() == marker]
            if closing:
                end = closing[-1]
        found.append((kind, "\n".join(lines[start:end]).strip() + "\n"))
        start = max(end, fm_end) + 1
    return found


def extract_definition(text: str) -> tuple[str, str] | None:
    """(kind, file text) of the first agent, task, skill or flow file in an answer."""
    found = extract_definitions(text)
    return found[0] if found else None


def name_of(text: str) -> str:
    found = frontmatter_at(text.splitlines(), 0)
    return str(found[0]["name"]) if found else ""


def with_name(text: str, name: str) -> str:
    """The file with `name:` in its frontmatter set to `name` (quoted when
    YAML needs it); the text unchanged without a frontmatter name line."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text
    value = json.dumps(name, ensure_ascii=False) if re.search(r"[:#'\"\[\]{}&*!|>%@`]|^\s|\s$", name) else name
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            break
        if re.match(r"name:", lines[index]):
            lines[index] = f"name: {value}"
            return "\n".join(lines)
    return text


def take_over_label(kind: str, name: str, several: bool = False) -> tuple[str, str]:
    """Button text and tooltip that take a file from an answer into its
    editor; with several files in one answer the button names its file."""
    place = "Flow editor" if kind == "flow" else f"{kind.title()} inspector"
    label = f"{place}: {name}" if several and name else place
    what = "SKILL.md" if kind == "skill" else f"{kind} file"
    if kind == "flow":
        tip = (f"Open this {what} in Flows › Edit (a new flow, or replaces the content of the flow "
               "of the same name); nothing is saved until you click Save")
    else:
        tip = f"Open this {what} in the {kind} inspector (replaces its content; nothing is saved until you click Save)"
    return label, tip
