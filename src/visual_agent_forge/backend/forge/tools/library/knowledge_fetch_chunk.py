from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_service import (
    KnowledgeService,
)


@ollama_tool(
    name="knowledge_fetch_chunk",
    description=(
        "Retrieve the content of a specific document chunk along with metadata and IDs of adjacent chunks "
        "(previous/next) for dynamic context expanding. "
        "To get a broader context, call knowledge_fetch_context_window."
    )
)
def knowledge_fetch_chunk(
    _project: ProjectContext,
    chunk_id: Annotated[int, Field(description="The unique numeric ID of the chunk to retrieve.")],
    max_chars: Annotated[int, Field(default=4000, description="Maximum character limit for the retrieved text.")] = 4000,
) -> str:

    db_path = _project.db_path

    try:
        session = get_session_by_path(db_path)
        try:
            service = KnowledgeService(db_session=session)
            data = service.fetch_chunk_with_neighbors(chunk_id)
        finally:
            session.close()

        if not data:
            return f"No chunk found with ID {chunk_id}."

        chunk = data["chunk"]
        prev_row = data["prev"]
        next_row = data["next"]

        # Formatting Neighbor Infos
        prev_info = f"{prev_row['id']} ({prev_row['header_path']})" if prev_row else "None (Beginning of file)"
        next_info = f"{next_row['id']} ({next_row['header_path']})" if next_row else "None (End of file)"

        content = chunk["content"] or ""
        truncated_content = content[:max_chars] if content else ""

        # Formatting Output for LLM
        result = (
            f"=== CHUNK {chunk['id']} METADATA ===\n"
            f"Document: {chunk['file_path']}\n"
            f"Header Path: {chunk['header_path']}\n"
            f"Position: Chunk {chunk['chunk_index'] + 1}\n"
            f"Previous Chunk ID: {prev_info}\n"
            f"Next Chunk ID: {next_info}\n"
            f"-----------------------------------\n\n"
            f"{truncated_content}"
        )

        if len(content) > max_chars:
            result += f"\n\n[Content truncated at {max_chars} characters...]"

        return result

    except Exception as e:
        return f"Failed to fetch chunk content: {e!s}"