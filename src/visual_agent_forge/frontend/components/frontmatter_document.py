"""
Visual Agent Forge - Frontmatter Document
=========================================
Editable model of a Markdown file with YAML frontmatter, without UI. The
inspectors' FrontmatterForm (flat fields + source view) and the flow editor
(step cards + source view) both edit files through it. Built on a ruamel.yaml round-trip
document, so edits only change what was edited: comments, key order,
quoting and the Markdown body stay as they are, and an unchanged document
is written back byte-exact.

Values are addressed by paths, e.g. ("steps", 2, "agent_id").
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from io import StringIO
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import CommentMark
from ruamel.yaml.tokens import CommentToken
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, ScalarString

# "---\n<yaml>---\n<body>"; the YAML part keeps its trailing newline and the
# body is taken verbatim, so an unchanged document is written back byte-exact.
_FRONTMATTER = re.compile(r"^---[ \t]*\n(.*?\n)?---[ \t]*(?:\n|$)(.*)$", re.DOTALL)


def make_round_trip_yaml() -> YAML:
    """ruamel.yaml configured to reproduce frontmatter files unchanged:
    comments, quoting, key order, `- key: value` list items and long lines
    (no re-wrapping) survive a load/dump cycle."""
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    # seq_map=True keeps "- id: x" on one line (False would emit "-\n  id: x")
    yaml.compact(seq_seq=False, seq_map=True)
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.whitespace_after_sequence_item = True
    yaml.width = 4096  # never re-wrap long values
    return yaml


def split_frontmatter(text: str) -> tuple[str, str] | None:
    """Splits a document into (yaml_text, body). Returns None if the text has
    no frontmatter block. Only CRLF line endings are normalized."""
    normalized = (text or "").replace("\r\n", "\n")
    match = _FRONTMATTER.match(normalized.lstrip("\ufeff"))
    if not match:
        return None
    return match.group(1) or "", match.group(2)


def join_frontmatter(yaml_text: str, body: str) -> str:
    if yaml_text and not yaml_text.endswith("\n"):
        yaml_text += "\n"
    return f"---\n{yaml_text}---\n{body}"


def dump_yaml(yaml: YAML, data: Any) -> str:
    stream = StringIO()
    yaml.dump(data, stream)
    return stream.getvalue()


Path = Sequence[str | int]
_MISSING = object()


def yaml_error_text(exc: YAMLError) -> str:
    """One line a person can act on, with the line of the file: ruamel's own
    message counts lines from the frontmatter's first line and runs over
    several lines with a link to its docs."""
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None)
    if mark is None or not problem:
        return f"Invalid YAML: {exc}"
    # +1: ruamel counts from 0; +1: the opening '---' line above the YAML
    return f"Invalid YAML in line {mark.line + 2}: {problem}"


class FrontmatterError(ValueError):
    """The text could not be parsed as frontmatter document."""


class FrontmatterDocument:
    def __init__(self, text: str = "") -> None:
        self.yaml = make_round_trip_yaml()
        self.data: CommentedMap = CommentedMap()
        self.body: str = ""
        self.version = 0  # bumped on every change
        self.set_text(text)

    # --- whole document ------------------------------------------------------

    def set_text(self, text: str) -> None:
        """Replaces the document. On a parse error the previous state is kept
        and FrontmatterError is raised."""
        parts = split_frontmatter(text)
        if parts is None:
            if text.strip():
                raise FrontmatterError("The file must start with a '---' frontmatter block.")
            data, body = CommentedMap(), ""
        else:
            yaml_text, body = parts
            try:
                data = self.yaml.load(yaml_text) if yaml_text.strip() else CommentedMap()
            except YAMLError as exc:
                raise FrontmatterError(yaml_error_text(exc)) from exc
            if not isinstance(data, CommentedMap):
                raise FrontmatterError("The frontmatter must be a mapping of keys to values.")
        self.data, self.body = data, body
        self.version += 1

    def set_body(self, body: str) -> None:
        """Replaces the Markdown part below the frontmatter."""
        self.body = body
        self.version += 1

    @property
    def text(self) -> str:
        yaml_text = dump_yaml(self.yaml, self.data) if self.data else ""
        return join_frontmatter(yaml_text, self.body)

    def to_plain(self) -> dict[str, Any]:
        """Deep copy as plain dicts/lists (e.g. for pydantic validation)."""
        return _plain(self.data)

    # --- path access ---------------------------------------------------------

    def get(self, path: Path, default: Any = None) -> Any:
        node: Any = self.data
        for key in path:
            try:
                node = node[key]
            except (KeyError, IndexError, TypeError):
                return default
        return node

    def set(self, path: Path, value: Any) -> None:
        """Sets a value, creating missing parent mappings. Keeps the quoting
        style of the value it replaces (e.g. "{{ topic }}" stays quoted)."""
        parent = self._container(path[:-1], create=True)
        key = path[-1]
        old = _get_child(parent, key)
        is_new_key = old is _MISSING and isinstance(parent, CommentedMap) and len(parent) > 0
        if isinstance(value, str) and not isinstance(value, ScalarString):
            if isinstance(old, ScalarString):
                value = type(old)(value)
            elif "{{" in value:
                # Template expressions are written "{{ like this }}", as in
                # the hand-written flow files
                value = DoubleQuotedScalarString(value)
        # A blank line that separated this mapping from what follows is stored
        # on its last entry; an appended key must go before it, not after.
        blank_lines = _take_trailing_blank_lines(parent) if is_new_key else None
        parent[key] = _to_commented(value)
        if blank_lines:
            _attach_trailing_blank_lines(parent, key, blank_lines)
        self.version += 1

    def ensure_key_before(self, path: Path, value: Any, before: str) -> None:
        """Creates the key at `path` (if missing) right before the sibling
        key `before`, e.g. a flow's 'inputs:' above its 'steps:' instead of
        at the end of the file."""
        parent = self._container(path[:-1], create=True)
        key = path[-1]
        if _get_child(parent, key) is not _MISSING:
            return
        if isinstance(parent, CommentedMap) and before in parent:
            parent.insert(list(parent.keys()).index(before), key, _to_commented(value))
            self.version += 1
        else:
            self.set(path, value)

    def delete(self, path: Path) -> None:
        parent = self._container(path[:-1], create=False)
        if parent is None:
            return
        key = path[-1]
        if _get_child(parent, key) is not _MISSING:
            del parent[key]
            self.version += 1

    def rename_key(self, path: Path, new_key: str) -> None:
        """Renames a mapping key in place (position and comments stay)."""
        parent = self._container(path[:-1], create=False)
        old_key = path[-1]
        if not isinstance(parent, CommentedMap) or old_key not in parent or new_key in parent:
            return
        position = list(parent.keys()).index(old_key)
        value = parent.pop(old_key)
        parent.insert(position, new_key, value)
        self.version += 1

    # --- list operations -----------------------------------------------------

    def insert(self, list_path: Path, index: int, value: Any) -> None:
        seq = self._sequence(list_path, create=True)
        seq.insert(max(0, min(index, len(seq))), _to_commented(value))
        self.version += 1

    def append(self, list_path: Path, value: Any) -> None:
        seq = self._sequence(list_path, create=True)
        self.insert(list_path, len(seq), value)

    def remove(self, list_path: Path, index: int) -> None:
        seq = self._sequence(list_path, create=False)
        if seq is not None and 0 <= index < len(seq):
            del seq[index]
            self.version += 1

    def move(self, list_path: Path, index: int, new_index: int) -> None:
        seq = self._sequence(list_path, create=False)
        if seq is None or not (0 <= index < len(seq)) or not (0 <= new_index < len(seq)):
            return
        if index == new_index:
            return
        item = seq.pop(index)
        seq.insert(new_index, item)
        self.version += 1

    # --- internals -----------------------------------------------------------

    def _container(self, path: Path, create: bool) -> Any:
        node: Any = self.data
        for key in path:
            child = _get_child(node, key)
            if child is _MISSING or child is None:
                if not create or not isinstance(key, str):
                    return None
                child = CommentedMap()
                node[key] = child
            node = child
        return node

    def _sequence(self, path: Path, create: bool) -> CommentedSeq | None:
        seq = self.get(path)
        if isinstance(seq, list):
            return seq
        if not create:
            return None
        seq = CommentedSeq()
        self.set(path, seq)
        return self.get(path)


def _take_trailing_blank_lines(node: Any) -> str | None:
    """Removes the blank lines that trail the last entry of a mapping (looking
    into nested last entries) and returns them; inline comments stay."""
    if isinstance(node, CommentedMap) and node:
        last = list(node.keys())[-1]
        slot = node.ca.items.get(last)
        token = slot[2] if slot and len(slot) > 2 else None
        if token is not None:
            head, _, rest = token.value.partition("\n")
            if rest and not rest.strip():
                if head.strip():
                    token.value = head + "\n"  # keep "# inline comment"
                else:
                    slot[2] = None
                return rest
            return None
        return _take_trailing_blank_lines(node[last])
    if isinstance(node, CommentedSeq) and node:
        return _take_trailing_blank_lines(node[-1])
    return None


def _attach_trailing_blank_lines(parent: CommentedMap, key: Any, blank_lines: str) -> None:
    value = parent[key]
    if isinstance(value, CommentedMap) and value:
        _attach_trailing_blank_lines(value, list(value.keys())[-1], blank_lines)
        return
    if isinstance(value, CommentedSeq) and value and isinstance(value[-1], CommentedMap):
        last = value[-1]
        _attach_trailing_blank_lines(last, list(last.keys())[-1], blank_lines)
        return
    parent.ca.items[key] = [None, None, CommentToken("\n" + blank_lines, CommentMark(0), None), None]


def _get_child(node: Any, key: str | int) -> Any:
    try:
        return node[key]
    except (KeyError, IndexError, TypeError):
        return _MISSING


def _to_commented(value: Any) -> Any:
    """Plain dicts/lists become ruamel containers (block style on dump)."""
    if isinstance(value, (CommentedMap, CommentedSeq)):
        return value
    if isinstance(value, dict):
        result = CommentedMap()
        for k, v in value.items():
            result[k] = _to_commented(v)
        return result
    if isinstance(value, list):
        return CommentedSeq(_to_commented(v) for v in value)
    return value


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, ScalarString):
        return str(value)
    return value
