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

TEXT_SUFFIXES = (".md", ".txt", ".json", ".yaml", ".yml")
MAX_CHARS = 200_000


def check_text_file(name: str, text: str) -> None:
    suffix = Path(name).suffix.lower()
    if suffix not in TEXT_SUFFIXES:
        raise ValueError(f"'{name}': only text files ({', '.join(TEXT_SUFFIXES)}); "
                         "a table goes through the table tools, a PDF through render_typst.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"The text has {len(text):,} characters, more than {MAX_CHARS:,}: split it into files.")


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="write_text_file",
    description=(
        "Saves a text file (Markdown, text, JSON, YAML) in your work folder: a draft, notes or a plan "
        "to work on over time. An existing file of that name is only replaced with replace=true; to "
        "change parts of it, use edit_text_file."
    ),
    data_note="{path, characters, replaced}",
)
def write_text_file(
    _project: ProjectContext,
    _session_id: str,
    name: Annotated[str, Field(description="File name with its type, e.g. 'blueprint.md'")],
    text: Annotated[str, Field(description="The whole content")],
    replace: Annotated[bool, Field(default=False, description="True: replace a file of that name")] = False,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    content = str(text or "")
    check_text_file(name, content)
    target = session_output_path(_project, _session_id, name)
    existed = target.exists()
    if existed and not replace:
        raise ValueError(f"'{target.name}' exists already: change parts of it with edit_text_file, "
                         "or replace it with replace=true.")
    target.write_text(content, encoding="utf-8")
    path = display_path(_project, target)
    if _json_output:
        return {"path": path, "characters": len(content), "replaced": existed}
    return f"Saved {path} ({len(content):,} characters{', replaced the old version' if existed else ''})."


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="edit_text_file",
    description=(
        "Changes a text file and saves it: replaces each 'old' passage with its 'new' one and inserts each "
        "insertion's 'text' after its 'after' passage (empty 'after': at the end). Quote passages as they "
        "are in the file (read it with read_file first); whitespace and quotation marks do not need to match. "
        "Says what was not found; the rest stays as it was. A file of the knowledge base is saved as a copy "
        "in your work folder."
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
