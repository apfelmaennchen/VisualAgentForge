"""
Visual Agent Forge - Data for people
====================================
A step's data as Markdown a reviewer can read, so a flow can show
`{{ steps.suggest }}` in a review step as it is, without a script that
formats it: a list of short records as a table, records with longer texts
one after another, nested lists of records as tables inside them.
"""

from __future__ import annotations

from typing import Any

SHORT = 80  # characters: longer texts leave the table layout


def label(key: str) -> str:
    """'target_folder' -> 'Target folder', '_row' -> 'Row'."""
    text = str(key).strip("_").replace("_", " ")
    return text[:1].upper() + text[1:]


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list) and all(_scalar(v) for v in value):
        return ", ".join(_cell(v) for v in value)
    return str(value).replace("|", "\\|").replace("\n", " ")


def _records(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(v, dict) for v in value)


def _flat_and_short(records: list[dict]) -> bool:
    return all(
        _scalar(v) and len(str(v or "")) <= SHORT or (isinstance(v, list) and all(_scalar(x) for x in v))
        for record in records for v in record.values()
    )


def _table(records: list[dict]) -> str:
    columns: list[str] = []
    for record in records:
        columns += [k for k in record if k not in columns]
    head = "| " + " | ".join(label(c) for c in columns) + " |"
    rule = "|" + "---|" * len(columns)
    rows = ["| " + " | ".join(_cell(r.get(c)) for c in columns) + " |" for r in records]
    return "\n".join([head, rule, *rows])


def _fields(record: dict, depth: int) -> str:
    parts = []
    for key, value in record.items():
        if _scalar(value) or (isinstance(value, list) and all(_scalar(v) for v in value)):
            text = _cell(value) if not isinstance(value, str) else value
            parts.append(f"**{label(key)}:** {text}" if "\n" not in text else f"**{label(key)}:**\n\n{text}")
        else:
            parts.append(f"**{label(key)}:**\n\n{readable(value, depth + 1)}")
    return "\n\n".join(parts)


def readable(value: Any, depth: int = 0) -> str:
    """Markdown for any JSON-like value."""
    if isinstance(value, str):
        return value
    if _scalar(value):
        return _cell(value)
    if _records(value):
        if _flat_and_short(value):
            return _table(value)
        return "\n\n---\n\n".join(f"**{i}.** " + _fields(r, depth) for i, r in enumerate(value, start=1))
    if isinstance(value, list):
        return "\n".join(f"- {readable(v, depth + 1)}" for v in value) or "(empty)"
    if isinstance(value, dict):
        return _fields(value, depth) or "(empty)"
    return str(value)
