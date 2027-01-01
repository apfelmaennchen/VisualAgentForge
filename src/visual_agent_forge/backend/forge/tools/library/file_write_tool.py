"""
Visual Agent Forge - Write and Edit Text Files
==============================================
A draft that grows over time (a blueprint, notes, a plan) is a file, not a
chat answer: write_text_file creates it in the session's work folder,
edit_text_file builds changes into it and saves them. Editing sends only
the changes, so a small model does not rewrite (and shorten) the whole
document each time; the passages are found as apply_text_edits finds them
(whitespace and quotation marks do not count, what is not found is said).

Only text formats, only the session's own folder: a file of a parent
session or the knowledge base is never changed, an edit saves a copy in
the session folder (copy_on_write_path), as the other tools do.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import glob
import shutil
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.text_edit_tool import apply_text_edits
from visual_agent_forge.backend.forge.tools.path_resolver import (
    copy_on_write_path,
    display_path,
    resolve_input_path,
    session_output_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.tools import ToolCategory

# Text and data a model may write: nothing that runs when it is opened.
# Scripts (a file from text of a web page or a mail that runs with the
# user's rights on a double click) and HTML (JavaScript in the browser)
# stay out: a script belongs into a flow as a script step the person sees.
# .typ is the markup render_typst keeps beside a document.
TEXT_SUFFIXES = (".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv", ".xml", ".svg", ".toml",
                 ".tex", ".typ", ".bib")
MAX_CHARS = 200_000
# Replacing a file keeps the old version beside it: a small model once
# replaced a 10,000-character blueprint with a new 5,700-character text
# instead of building on it, and the work was only in the chat history
KEPT_VERSIONS = 5
# A new text this much shorter than the old one gets a word in the answer
SHRUNK = 0.6


def check_text_file(name: str, text: str, suffixes: tuple[str, ...] = TEXT_SUFFIXES) -> None:
    suffix = Path(name).suffix.lower()
    if suffix not in suffixes:
        raise ValueError(f"'{name}': only text and data files ({', '.join(suffixes)}); no scripts or "
                         "HTML (a script goes into a flow as a script step), a PDF through render_typst.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"The text has {len(text):,} characters, more than {MAX_CHARS:,}: split it into files.")


def shortens_much(args: dict[str, Any], context: dict[str, Any] | None = None) -> str | bool:
    """Replacing a file by a much shorter text waits for a person: a model
    told it may lose half a file had already done so (gemma4:26b rewrote a
    file it was to edit, half of it gone); a word in its answer was not
    enough. The reason names both lengths for the approval card."""
    if not args.get("replace"):
        return False
    if not context or context.get("_project") is None:
        # The flow check reads the arguments only: whether it asks depends on the file
        raise ValueError("depends on the file it replaces")
    name = str(args.get("name") or "")
    target = session_output_path(context["_project"], context.get("_session_id") or "", name)
    if not target.is_file():
        return False
    old = len(target.read_text(encoding="utf-8", errors="replace"))
    new = len(str(args.get("text") or ""))
    if not old or new >= old * SHRUNK:
        return False
    return (f"Replaces {target.name} ({old:,} characters) by a text of {new:,} characters, "
            f"{1 - new / old:.0%} shorter. The old version is kept as a dated copy beside it.")


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="write_text_file",
    requires_approval=shortens_much,
    approval_note=f"when replace makes a file more than {1 - SHRUNK:.0%} shorter",
    description=(
        "Saves a text file (Markdown, text, JSON, YAML, CSV, XML, SVG, TOML, LaTeX, Typst; no scripts or HTML) "
        "in your work folder: a draft, notes, a plan or data "
        "to work on over time. The work folder is the chat's or the flow run's own folder in the "
        "project's workbench (in a loop of a flow, the pass's folder in it); give a file name only, "
        "no folder. The answer names the path; move_file files it into a project folder afterwards. "
        "An existing file of that name is only replaced with replace=true (its old version is kept as "
        "a dated copy); to change parts of it, use edit_text_file."
    ),
    data_note="{path, characters, replaced, backup}: path relative to the project "
              "(workbench/<work folder>/<name>); backup the old version's dated copy when one was "
              "replaced, else null",
)
def write_text_file(
    _project: ProjectContext,
    _session_id: str,
    name: Annotated[str, Field(description="File name with its type, no folder, e.g. 'blueprint.md'")],
    text: Annotated[str, Field(description="The whole content")],
    replace: Annotated[bool, Field(default=False, description="True: replace a file of that name")] = False,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    content = str(text or "")
    check_text_file(name, content)
    if "/" in name or "\\" in name:
        # Reduced to the file name before, the file landed elsewhere than
        # the path said and a flow read it at the wrong place
        raise ValueError(f"'{name}': a file name only; the file goes into your work folder, "
                         "move_file files it into a project folder afterwards.")
    target = session_output_path(_project, _session_id, name)
    existed = target.exists()
    if existed and not replace:
        raise ValueError(f"'{target.name}' exists already: change parts of it with edit_text_file, "
                         "or replace it with replace=true.")
    backup, old_chars = (keep_old_version(target), len(target.read_text(encoding="utf-8"))) if existed else (None, 0)
    target.write_text(content, encoding="utf-8")
    path = display_path(_project, target)
    if _json_output:
        return {"path": path, "characters": len(content), "replaced": existed,
                "backup": display_path(_project, backup) if backup else None}
    if not backup:
        return f"Saved {path} ({len(content):,} characters)."
    # The copy by file name only: a path would show it beside the chat as the draft
    answer = (f"Saved {path} ({len(content):,} characters), replaced the old version "
              f"({old_chars:,} characters); it is kept as {backup.name}.")
    if len(content) < old_chars * SHRUNK:
        answer += (f" The new text is {1 - len(content) / old_chars:.0%} shorter: if parts of the old one "
                   f"are missing, read {backup.name} and put them back with edit_text_file.")
    return answer


def keep_old_version(target: Path) -> Path:
    """A dated copy of the file before it is replaced; the oldest copies
    beyond KEPT_VERSIONS go."""
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    backup = target.with_name(f"{target.stem}.{stamp}{target.suffix}")
    counter = 1
    while backup.exists():  # two replacements within a second
        backup = target.with_name(f"{target.stem}.{stamp}-{counter}{target.suffix}")
        counter += 1
    shutil.copy2(target, backup)
    pattern = f"{glob.escape(target.stem)}.????-??-??_??????*{glob.escape(target.suffix)}"
    for old in sorted(target.parent.glob(pattern), key=lambda p: p.name)[:-KEPT_VERSIONS]:
        old.unlink()
    return backup


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="edit_text_file",
    description=(
        "Changes a text file (one write_text_file takes, also a Typst document's kept .typ) and saves it: replaces each 'old' passage with its 'new' one and inserts each "
        "insertion's 'text' after its 'after' passage (empty 'after': at the end). Quote passages as they "
        "are in the file (read it with read_file first); whitespace and quotation marks do not need to match. "
        "Every edit needs 'old' and 'new' ('new': '' deletes the passage), every insertion 'text'; one "
        "without changes nothing. Says what was not found; the rest stays as it was. A file of the "
        "knowledge base is saved as a copy in your work folder."
    ),
    data_note="{path, applied, not_found: [{kind: edit|insertion, find, new}], characters}",
)
def edit_text_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="The file, e.g. 'blueprint.md' or a path in the work folder")],
    edits: Annotated[
        list[dict[str, Any]] | None,
        Field(description="Replacements, e.g. [{'old': 'passage of the file', 'new': 'its replacement'}]"),
    ] = None,
    insertions: Annotated[
        list[dict[str, Any]] | None,
        Field(description="New passages, e.g. [{'after': 'passage of the file', 'text': 'new paragraph'}]"),
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    if not edits and not insertions:
        raise ValueError("Give edits or insertions.")
    source = resolve_input_path(_project, _session_id, file_path, extensions=set(TEXT_SUFFIXES))
    changed = apply_text_edits(text=source.read_text(encoding="utf-8"), edits=edits, insertions=insertions,
                               _json_output=True)
    check_text_file(source.name, changed["text"])
    target = copy_on_write_path(_project, _session_id, source)
    if changed["applied"]:
        target.write_text(changed["text"], encoding="utf-8")
    path = display_path(_project, target if changed["applied"] else source)
    if _json_output:
        return {"path": path, "applied": changed["applied"], "not_found": changed["not_found"],
                "characters": len(changed["text"])}
    lines = [f"Saved {path}: {changed['applied']} change(s)." if changed["applied"]
             else f"Nothing changed in {path}."]
    if target != source and changed["applied"]:
        lines.append(f"(A copy in your work folder; {display_path(_project, source)} stays as it was.)")
    lines += [f"Not found ({item['kind']}): {item['find']!r}: read the file and quote the passage as it is there"
              for item in changed["not_found"]]
    return "\n".join(lines)
