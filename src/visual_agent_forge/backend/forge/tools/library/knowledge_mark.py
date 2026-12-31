"""
Visual Agent Forge - Knowledge Base Tool: Mark for Attention
============================================================
Marks knowledge files 'needs attention' with a reason, shown in
Knowledge › Files next to the file's chunks and its metadata dialog:
Bibliography's check found no title, or one that does not fit the file
name. Before, the only place to act on that was the flow's review, far
from the document's text.

A note, nothing else changes: no approval. No agent has it by default; a
flow step passes it what its check found.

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
    name="knowledge_mark",
    description=(
        "Marks files of the knowledge base 'needs attention' with a reason, for the person to look at in "
        "Knowledge › Files (where they correct the file's title, authors, year and URL, or confirm it). "
        "Files under checked (looked at again and found fine) lose an earlier mark. Changes nothing else."
    ),
    data_note="{marked: [path], not_found: [path]}",
)
def knowledge_mark(
    _project: ProjectContext,
    notes: Annotated[dict[str, str], Field(
        description="File -> reason, e.g. {'ontology/a.pdf': 'no title found in the text'}; may be empty",
    )],
    checked: Annotated[list[str] | None, Field(
        default=None, description="Files checked and found fine: their earlier mark ends",
    )] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    marked, missing = file_metadata.mark(
        _project, {inside_knowledge(p): r for p, r in (notes or {}).items()},
        [inside_knowledge(p) for p in checked or []])
    if _json_output:
        return {"marked": marked, "not_found": missing}
    lines = [f"Marked {len(marked)} files 'needs attention' in Knowledge › Files."]
    if missing:
        lines.append("Not found: " + ", ".join(missing))
    return "\n".join(lines)
