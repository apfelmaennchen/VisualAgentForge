"""
Visual Agent Forge - Read a File
================================
Any document the knowledge base can index, read as text without indexing
it: a meeting transcript, notes, a Word file, slides. The conversion is the
knowledge base's (file_text), so both see a file the same way. A flow gets
the whole text (to split it with split_text and work on the parts); a chat
gets it in pieces, so one call does not fill the model's context.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import display_path, resolve_input_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import file_text
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES
from visual_agent_forge.schemas.tools import ToolCategory

# A chat gets this much per call, like a skill page (load_skill_resource)
CHAT_CHARS = 16_000


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="read_file",
    external_content=True,
    description=(
        "Reads a document from the work or knowledge folder as text: Markdown and text as they are; Word, "
        "PowerPoint, Excel, OpenDocument, PDF, CSV, HTML and e-books converted to Markdown, as the knowledge "
        "base reads them. In a chat it returns at most 16,000 characters per call (call again with 'start' for "
        f"the rest). Types: {', '.join(SUPPORTED_SUFFIXES)}."
    ),
    data_note="text: the whole file as Markdown (from 'start' on, without it all of it)",
    read_only=True,
)
def read_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name (e.g. 'meeting.docx') or path relative to the work or "
                                                "knowledge folder")],
    start: Annotated[int, Field(default=0, ge=0, description="Character to start at, for the rest of a long "
                                                             "file (the last call says where)")] = 0,
    _json_output: bool = False,
) -> str:
    path = resolve_input_path(_project, _session_id, file_path, extensions=set(SUPPORTED_SUFFIXES))
    text = file_text.to_markdown(path)
    if start > len(text):
        raise ValueError(f"'{path.name}' has {len(text):,} characters; start {start:,} is past its end.")
    if _json_output:
        # A flow gets all of it: cutting would let it go on with part of the file unseen
        return text[start:]
    piece = text[start:start + CHAT_CHARS]
    end = start + len(piece)
    header = (f"File '{path.name}' ({display_path(_project, path)}), {len(text):,} characters"
              + (f", characters {start:,} to {end:,}" if start or end < len(text) else "") + ":\n\n")
    rest = (f"\n\n[{len(text) - end:,} more characters: call read_file again with start={end}]"
            if end < len(text) else "")
    return header + piece + rest
