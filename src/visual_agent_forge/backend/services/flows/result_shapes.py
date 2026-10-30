"""
Visual Agent Forge - Result shapes
==================================
What fields a step's result has, for the flow check: a tool's `data_note`
(`{emails: [{email_id, date, sender}], matches}; body only with ...`) read
as a shape, and a task's `output_schema`. A shape is a dict of field name
to the shape of a list's records (or None for a plain value); `None` as a
whole means unknown, and a record written with `...` (any column of a
table) is open: every field passes.

The notes are written for people (the tool reference shows them), so the
reader is lenient: `(comments, with commas)` are skipped, `name: a|b` is a
plain value, and whatever it cannot read makes the shape unknown rather
than wrong.
"""

from __future__ import annotations

import re
from typing import Any

# A shape: field -> record shape of a list field (or None); OPEN accepts any field
Shape = dict[str, Any]
OPEN = "..."
_NAME = re.compile(r"[A-Za-z_]\w*")


def parse_note(note: str | None) -> Shape | None:
    """The shape of a data_note's leading `{...}`, or None."""
    text = (note or "").strip()
    if not text.startswith("{"):
        return None
    end = _closing(text, 0)
    return _record(text[1:end]) if end else None


def _closing(text: str, start: int) -> int | None:
    """Index of the bracket closing the one at `start`."""
    pairs, depth = {"{": "}", "[": "]", "(": ")"}, []
    for index in range(start, len(text)):
        char = text[index]
        if char in pairs:
            depth.append(pairs[char])
        elif depth and char == depth[-1]:
            depth.pop()
            if not depth:
                return index
    return None


def _split(text: str) -> list[str]:
    """Top-level comma-separated parts (commas in brackets stay)."""
    parts, depth, current = [], 0, ""
    for char in text:
        depth += char in "{[(" and 1 or 0
        depth -= char in "}])" and 1 or 0
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    return parts + [current]


def _record(body: str) -> Shape:
    shape: Shape = {}
    for part in _split(body):
        part = part.strip()
        if part.startswith("..."):
            shape[OPEN] = None
            continue
        name = _NAME.match(part)
        if not name:
            # e.g. "'_row': n": a table row whose columns are the file's
            shape[OPEN] = None
            continue
        rest = re.sub(r"\([^)]*\)", "", part[name.end():]).strip()
        value = rest[1:].strip() if rest.startswith(":") else ""
        shape[name.group()] = _items(value)
    return shape


def _items(value: str) -> Shape | None:
    """The record shape of a list of records (`[{a, b}]`), else None."""
    if value.startswith("[") and value[1:].lstrip().startswith("{"):
        start = value.index("{")
        end = _closing(value, start)
        return _record(value[start + 1:end]) if end else {OPEN: None}
    return None


def schema_shape(schema: Any) -> Shape | None:
    """The shape of an object output_schema (its properties; arrays of
    objects with theirs)."""
    if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
        return None
    shape: Shape = {}
    for name, prop in schema["properties"].items():
        items = prop.get("items") if isinstance(prop, dict) and prop.get("type") == "array" else None
        shape[name] = schema_shape(items) if isinstance(items, dict) and items.get("type") == "object" else None
    if schema.get("additionalProperties"):
        shape[OPEN] = None
    return shape


def tool_shape(tool: Any) -> Shape | None:
    return parse_note(getattr(tool, "data_note", None))


def unknown_field(shape: Shape | None, name: str) -> bool:
    """True when the shape is known, closed and has no field `name`."""
    return shape is not None and OPEN not in shape and name not in shape


def fields_text(shape: Shape) -> str:
    return ", ".join(name for name in shape if name != OPEN) or "-"
