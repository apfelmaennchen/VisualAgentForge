"""
Visual Agent Forge - Knowledge Base Tool: Context Window
=======================================================
A run of neighbouring chunks around one chunk, for more context.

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

MAX_NEIGHBOURS = 10
MAX_TOTAL_CHARS = 20000


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_fetch_context_window",
    external_content=True,
    description=(
        "Reads the text around a search hit: the chunk (chunk_id from knowledge_search) with "
        "'before' and 'after' chunks of the same document; 0 and 0 for the chunk alone. To read a "
        "whole section or a file part by part: knowledge_file_outline, then knowledge_fetch_chunks."
    ),
    data_note="text: the chunks around the hit; pass it on as {{ steps.<id> }}",
    read_only=True,
)
def knowledge_fetch_context_window(
    _project: ProjectContext,
    chunk_id: Annotated[int, Field(description="Chunk ID of the hit, from knowledge_search")],
    before: Annotated[int, Field(default=1, description=f"Chunks before it (0-{MAX_NEIGHBOURS})")] = 1,
    after: Annotated[int, Field(default=1, description=f"Chunks after it (0-{MAX_NEIGHBOURS})")] = 1,
    _json_output: bool = False,
) -> str:
    if _json_output and max(int(before), int(after)) > MAX_NEIGHBOURS:
        # A chat model reads on; in a flow a cut-off window would lose text unseen
        raise ValueError(f"'before' and 'after' are at most {MAX_NEIGHBOURS} (here {before} and {after}). To read "
                         "a whole section or chapter: knowledge_fetch_chunks with first_chunk and last_chunk from "
                         "knowledge_file_outline.")
    data = with_knowledge(
        _project,
        lambda db: knowledge_service.fetch_context_window(
            db,
            chunk_id=int(chunk_id),
            before=clamp(before, 0, MAX_NEIGHBOURS, 1),
            after=clamp(after, 0, MAX_NEIGHBOURS, 1),
        ),
    )
    if not data:
        return f"No chunk with ID {chunk_id}. Use knowledge_search to find chunk IDs."

    output = [f"=== CONTEXT (document: {data['file_path']}) ==="]
    total = 0
    for row in data["chunks"]:
        marker = " [ANCHOR]" if row["chunk_index"] == data["center_index"] else ""
        text = row["content"] or ""
        if total + len(text) > MAX_TOTAL_CHARS:
            output.append(f"\n[Stopped after {MAX_TOTAL_CHARS:,} characters; fetch the rest with a smaller window]")
            break
        total += len(text)
        output.append(f"\n--- Chunk ID: {row['id']}{marker} | Section: {row['header_path']} ---\n{text}")
    return "\n".join(output)
