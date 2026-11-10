"""
Visual Agent Forge - Knowledge Fetch Chunks Tool
================================================
Reads a range of one knowledge file, from its first to its last chunk (the
ids knowledge_file_outline gives for a section or a reading window): a
whole portion in one call, in order, with its section headings.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import knowledge_service
from visual_agent_forge.schemas.tools import ToolCategory

MAX_CHUNKS = 50
MAX_TOTAL_CHARS = 60_000


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_fetch_chunks",
    external_content=True,
    description=(
        "Reads a section or a reading window of a knowledge file: from first_chunk to last_chunk "
        f"as knowledge_file_outline gives them, up to {MAX_CHUNKS} chunks, in order, with their "
        "headings. For the text around a search hit use knowledge_fetch_context_window."
    ),
    data_note="text: the chunks in order, each section under its heading; pass it on as {{ steps.<id> }}",
    read_only=True,
)
def knowledge_fetch_chunks(
    _project: ProjectContext,
    first_chunk: Annotated[int, Field(description="Id of the first chunk to read")],
    last_chunk: Annotated[int, Field(description="Id of the last chunk to read (same file)")],
) -> str:
    data = with_knowledge(
        _project, lambda db: knowledge_service.fetch_chunk_range(db, int(first_chunk), int(last_chunk))
    )
    chunks = data["chunks"]
    if len(chunks) > MAX_CHUNKS:
        raise ValueError(
            f"The range has {len(chunks)} chunks; read at most {MAX_CHUNKS} at once "
            "(knowledge_file_outline with max_chunks plans the portions)."
        )
    output = [f"=== {data['file_path']}: chunks {first_chunk}-{last_chunk} ({len(chunks)}) ==="]
    section = None
    total = 0
    for row in chunks:
        text = row["content"] or ""
        if total + len(text) > MAX_TOTAL_CHARS:
            output.append(f"\n[Stopped at chunk {row['id']} after {MAX_TOTAL_CHARS:,} characters; "
                          f"read from chunk {row['id']} on in a second call]")
            break
        total += len(text)
        if row["header_path"] != section:
            section = row["header_path"]
            output.append(f"\n## {section}")
        output.append(text)
    return "\n\n".join(output)
