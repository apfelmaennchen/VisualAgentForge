"""
Visual Agent Forge - Knowledge Base Tool: Fetch Chunk
=====================================================
Full text of one chunk found by knowledge_search, with the IDs of its
neighbours for reading on.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_search import clamp, with_knowledge
from visual_agent_forge.backend.services.knowledge import knowledge_service
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_fetch_chunk",
    description=(
        "Returns the full text of one knowledge chunk (by chunk_id from knowledge_search) "
        "and the IDs of the previous/next chunk. For more context use "
        "knowledge_fetch_context_window."
    ),
)
def knowledge_fetch_chunk(
    _project: ProjectContext,
    chunk_id: Annotated[int, Field(description="Chunk ID from knowledge_search")],
    max_chars: Annotated[int, Field(default=4000, description="Maximum characters (500-20000)")] = 4000,
) -> str:
    limit = clamp(max_chars, 500, 20_000, 4000)
    data = with_knowledge(_project, lambda db: knowledge_service.fetch_chunk_with_neighbors(db, int(chunk_id)))
    if not data:
        return f"No chunk with ID {chunk_id}. Use knowledge_search to find chunk IDs."

    chunk, previous, following = data["chunk"], data["prev"], data["next"]
    previous_info = f"{previous['id']} ({previous['header_path']})" if previous else "none (start of file)"
    next_info = f"{following['id']} ({following['header_path']})" if following else "none (end of file)"
    content = chunk["content"] or ""
    result = (
        f"=== CHUNK {chunk['id']} ===\n"
        f"Document: {chunk['file_path']}\n"
        f"Section: {chunk['header_path']}\n"
        f"Position: chunk {chunk['chunk_index'] + 1}\n"
        f"Previous chunk: {previous_info}\n"
        f"Next chunk: {next_info}\n"
        f"-----------------------------------\n\n"
        f"{content[:limit]}"
    )
    if len(content) > limit:
        result += f"\n\n[Text cut after {limit} characters]"
    return result
