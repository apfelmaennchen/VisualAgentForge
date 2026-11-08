"""
Visual Agent Forge - Knowledge File Outline Tool
================================================
The sections of an indexed knowledge file with the chunk range of each
(first/last chunk id, count): an agent sees how a document is built and
reads it part by part instead of searching blindly. With `max_chunks` it
also plans the reading: portions of at most that many chunks (small sections
share one, long ones are split), each read with one knowledge_fetch_chunks
call; a flow loops over them (a tool step, then a loop).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

import json
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import knowledge_service
from visual_agent_forge.schemas.tools import ToolCategory

MAX_WINDOW = 50


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_file_outline",
    external_content=True,
    description=(
        "Returns the outline of an indexed knowledge file as JSON: total chunks, its sections "
        "(header, first_chunk, last_chunk, chunk_count) and 'windows': reading portions of at most "
        f"max_chunks chunks (default {MAX_WINDOW}), each to read with one knowledge_fetch_chunks call."
    ),
    data_note="{file_path, total_chunks, sections: [{header, first_chunk, last_chunk, chunk_count}], "
              "windows: [{title, headers, first_chunk, last_chunk, chunk_count}]}; small sections share a window, "
              "one larger than max_chunks comes in parts",
    read_only=True,
)
def knowledge_file_outline(
    _project: ProjectContext,
    file_path: Annotated[str, Field(description="Relative path of the file in knowledge/, e.g. 'contracts/vendor.pdf'")],
    max_chunks: Annotated[
        int | None,
        Field(default=None, description=f"Reading portions of at most this many chunks (1-{MAX_WINDOW}, about 260 "
                                        f"tokens each; default {MAX_WINDOW}): size them to the context of the "
                                        "agent that reads them, e.g. 18 for 32k"),
    ] = None,
) -> str:
    relative = knowledge_service.normalize_sub_path(str(file_path or "").strip()).rstrip("/")
    if not relative:
        raise ValueError("File path cannot be empty.")

    rows = with_knowledge(_project, lambda db: knowledge_service.get_file_outline(db, relative))
    if not rows:
        raise ValueError(
            f"No indexed chunks for '{relative}': check the path (knowledge_list_structure lists "
            "the folders, knowledge_search finds files) or index the file in Knowledge first."
        )

    sections = knowledge_service.outline_sections(rows)
    result = {
        "file_path": relative,
        "total_chunks": len(rows),
        "sections": [
            {"header": s["header"], "first_chunk": s["ids"][0], "last_chunk": s["ids"][-1],
             "chunk_count": len(s["ids"])}
            for s in sections
        ],
    }
    # Always there: a flow that loops over the windows without max_chunks still runs
    size = min(max(int(max_chunks or MAX_WINDOW), 1), MAX_WINDOW)
    result["windows"] = knowledge_service.reading_windows(sections, size)
    return json.dumps(result, indent=2, ensure_ascii=False)
