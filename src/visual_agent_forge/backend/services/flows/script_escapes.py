r"""
Visual Agent Forge - Doubled backslashes in flow scripts
========================================================
A model that writes a script as if inside a JSON string doubles its
backslashes: `"\\n".join(lines)` is a backslash and an n, not a line
break, so a review table or a saved file becomes one long line with `\n`
in it; `r"^\\d+"` in a raw string matches a backslash and a d, not a
digit. Both run without an error, so the trial does not see them (only a
pattern that no longer compiles, `r"[.)\\-:]"`, failed there).
inkling-2-mini wrote them in each of its last three bench runs, five
places (2026-11-27). The flow check reports them as errors, which a
correction round fixes.

Left alone: what looks for a backslash and an n on purpose (the first
argument of `replace`, `split`, `find`, `in` …: unescaping a text that
has them), and an ordinary string given to `re` (`"\\d"` is the regex
`\d` there).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import re

# methods whose first argument is what the code looks for in a text
_SEARCH_METHODS = {"replace", "split", "rsplit", "find", "rfind", "index", "rindex", "count",
                   "startswith", "endswith", "strip", "lstrip", "rstrip", "partition", "rpartition"}
# a backslash and n or t in the string's value: "\\n" in an ordinary string
_LITERAL_ESCAPE = re.compile(r"(?<!\\)\\[nt]")
# two backslashes before a regex class or an escaped sign: r"\\d" in a raw string
_DOUBLED_IN_RAW = re.compile(r"(?<!\\)\\\\[dDsSwWbBnt.()\[\]{}+*?|^$-]")


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _is_search_argument(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    if isinstance(parent, ast.Call) and parent.args and parent.args[0] is node:
        func = parent.func
        return isinstance(func, ast.Attribute) and func.attr in _SEARCH_METHODS
    return isinstance(parent, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops)


def _in_re_call(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    parent = parents.get(node)
    if isinstance(parent, ast.Call):
        func = parent.func
        return (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                and func.value.id == "re")
    return False


def _prefix(code: str, node: ast.AST) -> str:
    """The letters before the quote: r, f, rb …"""
    segment = ast.get_source_segment(code, node) or ""
    match = re.match(r"([A-Za-z]*)['\"]", segment)
    return match.group(1).lower() if match else ""


def problems(code: str) -> list[str]:
    """One message per string with doubled backslashes, with its line in
    the code block."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []  # the loader reports that
    parents = _parents(tree)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            values = [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and not isinstance(parents.get(node), ast.JoinedStr):
            values = [node.value]
        else:
            continue
        text = "".join(values)
        if "\\" not in text:
            continue
        if "r" in _prefix(code, node):
            match = _DOUBLED_IN_RAW.search(text)
            if match:
                wrong = match.group(0)
                found.append((node.lineno,
                    f"line {node.lineno}: the raw string has '{wrong}', two backslashes: as a regex it matches a "
                    f"backslash followed by '{wrong[2]}', not '\\{wrong[2]}'. In a raw string write one "
                    f"backslash: '\\{wrong[2]}'."))
            continue
        if _is_search_argument(node, parents) or _in_re_call(node, parents):
            continue
        match = _LITERAL_ESCAPE.search(text)
        if match:
            letter = match.group(0)[1]
            name = "line break" if letter == "n" else "tab"
            found.append((node.lineno,
                f"line {node.lineno}: '\\\\{letter}' is a backslash and an {letter}, not a {name}: the text gets "
                f"'\\{letter}' in it (a table or a file becomes one long line). Write '\\{letter}' with one "
                f"backslash, as in a .py file. (A backslash on purpose: chr(92).)"))
    return [message for _, message in sorted(found)]
