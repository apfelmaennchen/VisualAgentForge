"""
Visual Agent Forge - Knowledge File Outline Tool
================================================
The sections of an indexed knowledge file with the chunk range of each
(first/last chunk id, count): an agent sees how a document is built and
reads it part by part (knowledge_fetch_chunk, knowledge_fetch_context_window)
instead of searching blindly.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

import json
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_search import (
    with_knowledge,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.tools import ToolCategory


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_file_outline",
    description=(
        "Returns the structural outline of a knowledge file as a JSON string, "
        "including total chunks and section boundaries (first_chunk, last_chunk, chunk_count)."
    ),
)
def knowledge_file_outline(
    _project: ProjectContext,
    file_path: Annotated[str, Field(description="Relative path of the file in knowledge/, e.g. 'contracts/vendor.pdf'")],
) -> str:
    from visual_agent_forge.backend.services.knowledge.knowledge_service import (
        get_file_outline,
        normalize_sub_path,
    )

    relative = normalize_sub_path(str(file_path or "").strip()).rstrip("/")
    if not relative:
        raise ValueError("File path cannot be empty.")

    rows = with_knowledge(_project, lambda db: get_file_outline(db, relative))
    if not rows:
        return json.dumps({
            "file_path": relative,
            "total_chunks": 0,
            "sections": [],
            "message": f"No indexed chunks found for file '{relative}'."
        })

    # Consecutive chunks under the same heading path form one section
    sections = []
    current_header = None
    current_first = None
    current_last = None
    current_count = 0

    for r in rows:
        header = r["header_path"] or "(General / Uncategorized)"
        chunk_id = r["id"]

        if header != current_header:
            if current_count > 0:
                sections.append({
                    "header": current_header,
                    "first_chunk": current_first,
                    "last_chunk": current_last,
                    "chunk_count": current_count,
                })
            current_header = header
            current_first = chunk_id
            current_last = chunk_id
            current_count = 1
        else:
            current_last = chunk_id
            current_count += 1

    if current_count > 0:
        sections.append({
            "header": current_header,
            "first_chunk": current_first,
            "last_chunk": current_last,
            "chunk_count": current_count,
        })

    result = {
        "file_path": relative,
        "total_chunks": len(rows),
        "sections": sections,
    }

    return json.dumps(result, indent=2)
