"""
Visual Agent Forge - Read a File
================================
Any document the knowledge base can index, read as text without indexing
it: a meeting transcript, notes, a Word file, slides. The conversion is the
knowledge base's (file_text), so both see a file the same way. A flow gets
the whole text (to split it with split_text and work on the parts); a chat
gets it in pieces sized to the agent's context, so one call does not fill
it. A long file starts with its outline, and one section can be read by
its heading: a draft that grows over weeks is read and changed
(edit_text_file) part by part.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import display_path, resolve_input_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import file_text
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES
from visual_agent_forge.schemas.tools import ToolCategory

# A chat gets a quarter of the agent's context per call (the rest is the
# system prompt, the history and the answer); characters per token as the
# history's estimate (session_history)
CONTEXT_SHARE = 0.25
CHARS_PER_TOKEN = 3.5
MIN_CHARS, MAX_CHARS = 4_000, 48_000
# When the agent's context is not known (a tool run outside a chat)
DEFAULT_CHARS = 16_000
OUTLINE_HEADINGS = 80  # more: only the top two levels, so the outline stays short

# Text the knowledge base does not index but an agent writes and edits
# (write_text_file, edit_text_file): read as it is, not converted
# Read as they are; .typ is the markup render_typst keeps beside a document
PLAIN_TEXT_SUFFIXES = (".json", ".yaml", ".yml", ".typ", ".tsv", ".xml", ".svg", ".toml", ".tex")
READABLE_SUFFIXES = (*SUPPORTED_SUFFIXES, *PLAIN_TEXT_SUFFIXES)

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass
class Heading:
    level: int
    title: str
    start: int  # character where the heading line begins
    end: int = 0  # where its section ends: the next heading of its level or higher


def piece_chars(num_ctx: int, default: int | None = None) -> int:
    """What a chat gets per call; `default` (DEFAULT_CHARS) when the context
    is not known."""
    if not num_ctx:
        return DEFAULT_CHARS if default is None else default
    return max(MIN_CHARS, min(MAX_CHARS, int(num_ctx * CONTEXT_SHARE * CHARS_PER_TOKEN)))


def headings(text: str) -> list[Heading]:
    """The Markdown headings outside code blocks, each with its section's span."""
    found: list[Heading] = []
    position, fenced = 0, False
    for line in text.splitlines(keepends=True):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (match := _HEADING.match(line.rstrip("\n"))):
            found.append(Heading(len(match.group(1)), match.group(2).strip(), position))
        position += len(line)
    for index, heading in enumerate(found):
        heading.end = next((h.start for h in found[index + 1:] if h.level <= heading.level), len(text))
    return found


def outline(found: list[Heading]) -> str:
    shown = found if len(found) <= OUTLINE_HEADINGS else [h for h in found if h.level <= 2]
    lines = [f"{'  ' * (h.level - 1)}- {h.title} · characters {h.start:,}–{h.end:,}" for h in shown]
    if len(shown) < len(found):
        lines.append(f"  ({len(found) - len(shown)} lower headings not shown)")
    return "\n".join(lines)


def find_section(text: str, section: str, start: int, name: str) -> Heading:
    """The heading named `section` (as written, case and '#' aside; else the
    one heading that contains it), the first at or after `start`."""
    found = headings(text)
    wanted = section.strip().lstrip("#").strip().lower()
    candidates = [h for h in found if h.start >= start] or found
    exact = [h for h in candidates if h.title.lower() == wanted]
    if exact:
        return exact[0]
    partial = [h for h in candidates if wanted and wanted in h.title.lower()]
    if len(partial) == 1:
        return partial[0]
    if not found:
        raise ValueError(f"'{name}' has no headings; read it with 'start' instead of 'section'.")
    which = "several headings contain" if partial else "no heading is"
    raise ValueError(f"In '{name}' {which} '{section}'. Its headings:\n{outline(found)}")


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="read_file",
    external_content=True,
    description=(
        "Reads a document from the work or knowledge folder as text: Markdown, text, JSON, YAML, XML, SVG, "
        "TOML, LaTeX and Typst markup as they are; Word, PowerPoint, Excel, OpenDocument, PDF, CSV, HTML and e-books converted to "
        "Markdown, as the knowledge base reads them. In a chat it returns a part per call (a quarter of your context; call again with "
        "'start' for the rest); a longer file starts with its outline (headings with their characters), and "
        f"'section' reads one section by its heading. Types: {', '.join(READABLE_SUFFIXES)}."
    ),
    data_note="text: the whole file as Markdown (from 'start' on, without it all of it); "
              "the section under one heading only with section",
    read_only=True,
)
def read_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name (e.g. 'meeting.docx') or path relative to the work or "
                                                "knowledge folder")],
    start: Annotated[int, Field(default=0, ge=0, description="Character to start at, for the rest of a long "
                                                             "file (the last call or the outline says where); "
                                                             "with 'section': where to look for its heading, "
                                                             "for a heading the file has twice")] = 0,
    section: Annotated[str, Field(default="", description="A heading of the file, e.g. 'Costs': only its "
                                                          "section, with its subsections")] = "",
    _num_ctx: int = 0,
    _json_output: bool = False,
) -> str:
    path = resolve_input_path(_project, _session_id, file_path, extensions=set(READABLE_SUFFIXES))
    if path.suffix.lower() in PLAIN_TEXT_SUFFIXES:
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        text = file_text.to_markdown(path)
    if start > len(text):
        raise ValueError(f"'{path.name}' has {len(text):,} characters; start {start:,} is past its end.")
    where = f"File '{path.name}' ({display_path(_project, path)}), {len(text):,} characters"
    if section:
        heading = find_section(text, section, start, path.name)
        first, last = heading.start, heading.end
        where += f", section '{heading.title}'"
    else:
        first, last = start, len(text)
    if _json_output:
        # A flow gets all of it: cutting would let it go on with part of the file unseen
        return text[first:last]

    size = piece_chars(_num_ctx)
    end = min(last, first + size)
    parts = [where + (f", characters {first:,} to {end:,}" if first or end < len(text) else "") + ":"]
    if not section and start == 0 and len(text) > size and (found := headings(text)):
        parts.append(f"Outline (read a part with section='<heading>' or start=<character>):\n{outline(found)}")
    parts.append(text[first:end])
    if end < last:
        of = " of the section" if section else ""
        parts.append(f"[{last - end:,} more characters{of}: call read_file again with start={end}]")
    return "\n\n".join(parts)
