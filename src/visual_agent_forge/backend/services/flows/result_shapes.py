"""
Visual Agent Forge - Result shapes
==================================
What fields a step's result has, for the flow check: a tool's `data_note`
(`{emails: [{email_id, date, sender}], matches}; body only with ...`) read
as a shape, a task's `output_schema`, an inline script's return statements
(a list, or a dict with fixed keys), and a loop's (a list). A tool
whose note starts with `text` gives text: no fields at all. A field the
note gives `only with <argument>` is left out when the step does not set
that argument (marked, so the check can say why). A shape is a dict of field name
to the shape of a list's records (or None for a plain value); `None` as a
whole means unknown, and a record written with `...` (any column of a
table) is open: every field passes.

The notes are written for people (the tool reference shows them), so the
reader is lenient: `(comments, with commas)` are skipped, `name: a|b` is a
plain value, and whatever it cannot read makes the shape unknown rather
than wrong.
"""

from __future__ import annotations

import ast
import re
from typing import Any

# A shape: field -> record shape of a list field (or None); OPEN accepts any field
Shape = dict[str, Any]
OPEN = "..."
# A result that is a list: no fields at all (a loop's results, a script's list)
LIST = "[]"
LIST_SHAPE: Shape = {LIST: None}
# A result that is text: a note starting with "text" (`text: the chunks in order`).
# Not a name a field can have: a script returning {"text": ...} was taken for
# text, and the check turned a right `steps.x.text` into `steps.x` (2026-12-20)
TEXT = "<text>"
TEXT_SHAPE: Shape = {TEXT: None}
# A field left out since an argument is not set: "?body" -> "include_body"
_ONLY = "?"
_ONLY_WITH = re.compile(r"(\w+) only with (\w+)")
_NAME = re.compile(r"[A-Za-z_]\w*")


def parse_note(note: str | None, inputs: dict[str, Any] | None = None) -> Shape | None:
    """The shape of a data_note's leading `{...}`, or None. With the step's
    inputs, fields `only with` an argument it does not set are left out."""
    text = (note or "").strip()
    if text.lower().startswith("text") and not text[4:5].isalnum() and text[4:5] != "_":
        return TEXT_SHAPE
    if not text.startswith("{"):
        return None
    end = _closing(text, 0)
    if not end:
        return None
    shape = _record(text[1:end])
    if inputs is not None:
        for field, argument in _ONLY_WITH.findall(text[end + 1:]):
            if not _is_set(inputs.get(argument)):
                _leave_out(shape, field, argument)
    return shape


def _is_set(value: Any) -> bool:
    if isinstance(value, str):
        # A template decides at run time: count it as set
        return "{{" in value or value.strip().lower() not in ("", "false", "no", "0")
    return bool(value)


def _leave_out(shape: Shape, field: str, argument: str) -> None:
    if field in shape:
        del shape[field]
        shape[_ONLY + field] = argument
    for value in shape.values():
        if isinstance(value, dict):
            _leave_out(value, field, argument)


def field_names(shape: Shape) -> list[str]:
    return [name for name in shape if name not in (OPEN, LIST, TEXT) and not name.startswith(_ONLY)]


def only_with(shape: Shape | None, name: str) -> str:
    """Why a field is missing, when an argument would bring it."""
    argument = (shape or {}).get(_ONLY + name)
    return f" '{name}' comes only with '{argument}: true' on the tool step." if argument else ""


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


def tool_shape(tool: Any, inputs: dict[str, Any] | None = None) -> Shape | None:
    return parse_note(getattr(tool, "data_note", None), inputs)


def script_shape(code: str, function: str) -> Shape | None:
    """What an inline function returns, when every return says so plainly:
    a list (a list literal or comprehension, list()/sorted(), or a name
    only ever bound to a list), text (a string, an f-string, str() or
    "...".join()), or a dict literal with string keys (its keys).
    Anything else: unknown."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    node = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function), None)
    if node is None:
        return None
    lists = _list_names(node)
    shapes = [_returned(r.value, lists) for r in ast.walk(node) if isinstance(r, ast.Return) and r.value is not None]
    if not shapes or any(s is None for s in shapes):
        return None
    for whole in (LIST_SHAPE, TEXT_SHAPE):
        if all(s == whole for s in shapes):
            return whole
    if any(s in (LIST_SHAPE, TEXT_SHAPE) for s in shapes):
        return None
    keys: Shape = {}
    for found in shapes:
        keys.update(found)
    return keys


def _is_text(value: ast.AST) -> bool:
    """'a', f'...', str(x), '...'.join(...), 'a' + b with a text on the left."""
    if isinstance(value, ast.JoinedStr) or (isinstance(value, ast.Constant) and isinstance(value.value, str)):
        return True
    if isinstance(value, ast.Call):
        func = value.func
        if isinstance(func, ast.Name) and func.id == "str":
            return True
        if isinstance(func, ast.Attribute) and func.attr in ("join", "format", "strip") and _is_text(func.value):
            return True
    return isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add) and _is_text(value.left)


def _list_names(function: ast.FunctionDef) -> set[str]:
    """Names every assignment in the function binds to a list."""
    bound: dict[str, bool] = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bound[target.id] = bound.get(target.id, True) and _is_list(node.value)
    return {name for name, is_list in bound.items() if is_list}


def _is_list(value: ast.AST) -> bool:
    if isinstance(value, (ast.List, ast.ListComp)):
        return True
    return (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
            and value.func.id in ("list", "sorted"))


def _returned(value: ast.AST, lists: set[str]) -> Shape | None:
    if _is_list(value) or (isinstance(value, ast.Name) and value.id in lists):
        return LIST_SHAPE
    if _is_text(value):
        return TEXT_SHAPE
    if isinstance(value, ast.Dict) and value.keys and all(
            isinstance(k, ast.Constant) and isinstance(k.value, str) for k in value.keys):
        return {k.value: None for k in value.keys}
    return None


def unknown_field(shape: Shape | None, name: str) -> bool:
    """True when the shape is known, closed and has no field `name`."""
    return shape is not None and OPEN not in shape and name not in shape


def fields_text(shape: Shape) -> str:
    return ", ".join(field_names(shape)) or "-"
