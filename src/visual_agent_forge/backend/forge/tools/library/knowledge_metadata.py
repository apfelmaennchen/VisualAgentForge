"""
Visual Agent Forge - Knowledge Base Tool: Metadata
==================================================
Keeps what a flow found about knowledge files: the bibliographic data read
from each (title, authors, year …), shown in Knowledge › Files and filled
into the file's metadata dialog, and a 'needs attention' mark with its
reason (Bibliography's check found no title, or one that does not fit the
file name). Before, the data was only in the run's result, the dialog
empty, and the review the only place to act, far from the document's text.

Data a person saved is never overwritten. Notes only, the file is not
touched: no approval. No agent has it by default; a flow step passes it
what it found.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_move import inside_knowledge
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import file_metadata
from visual_agent_forge.schemas.tools import ToolCategory


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_metadata",
    description=(
        "Keeps what was found about files of the knowledge base, for the person in Knowledge › Files: "
        "the bibliographic data read from each (shown with the file and filled into its metadata dialog; "
        "data the person saved is never overwritten) and a 'needs attention' mark with its reason. Files "
        "under checked (read again and found fine) lose an earlier mark. The files are not changed."
    ),
    data_note="{noted: [path], not_found: [path]}",
)
def knowledge_metadata(
    _project: ProjectContext,
    found: Annotated[dict[str, dict[str, Any]] | None, Field(
        default=None,
        description="File -> {title, authors, year, published_in, doi, kind} as read; missing fields stay empty",
    )] = None,
    attention: Annotated[dict[str, str] | None, Field(
        default=None, description="File -> why it needs a look, e.g. {'ontology/a.pdf': 'no title found in the text'}",
    )] = None,
    checked: Annotated[list[str] | None, Field(
        default=None, description="Files checked and found fine: their earlier mark ends",
    )] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    noted, missing = file_metadata.note(
        _project, {inside_knowledge(p): d for p, d in (found or {}).items()},
        {inside_knowledge(p): r for p, r in (attention or {}).items()},
        [inside_knowledge(p) for p in checked or []])
    if _json_output:
        return {"noted": noted, "not_found": missing}
    marked = len(attention or {})
    lines = [f"Kept the data of {len(noted)} files in Knowledge › Files"
             + (f", {marked} marked 'needs attention'." if marked else ".")]
    if missing:
        lines.append("Not found: " + ", ".join(missing))
    return "\n".join(lines)
