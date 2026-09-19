from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_service import (
    KnowledgeService,
)


@ollama_tool(
    name="knowledge_fetch_context_window",
    description="Retrieve a sequence of adjacent chunks around a central chunk_id to get a broader context."
)
def knowledge_fetch_context_window(
    _project: ProjectContext,
    chunk_id: Annotated[int, Field(description="The anchor chunk_id around which to expand.")],
    before: Annotated[int, Field(default=1, description="Number of chunks to include BEFORE the anchor.")] = 1,
    after: Annotated[int, Field(default=1, description="Number of chunks to include AFTER the anchor.")] = 1,
) -> str:

    db_path = _project.db_path

    try:
        session = get_session_by_path(db_path)
        try:
            service = KnowledgeService(db_session=session)
            data = service.fetch_context_window(chunk_id=chunk_id, before=before, after=after)
        finally:
            session.close()

        if not data:
            return f"Anchor chunk {chunk_id} not found."

        file_path = data["file_path"]
        center_idx = data["center_index"]
        chunks = data["chunks"]

        output = [f"=== CONTEXT WINDOW (Document: {file_path}) ==="]
        for r in chunks:
            is_anchor = " [ANCHOR]" if r["chunk_index"] == center_idx else ""
            output.append(
                f"\n--- Chunk ID: {r['id']}{is_anchor} | Section: {r['header_path']} ---\n"
                f"{r['content']}"
            )

        return "\n".join(output)

    except Exception as e:
        return f"Failed to fetch context window: {e!s}"