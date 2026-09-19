from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_service import (
    KnowledgeService,
)
from visual_agent_forge.config import settings

SNIPPET_LENGTH = settings.DEFAULT_SNIPPET_LENGTH


@ollama_tool(
    name="knowledge_list_structure",
    description=(
        "Lists the high-level folder structure of the project's knowledge base. "
        "Use this tool to explore available sub-directories before searching, "
        "so you can pass a precise 'sub_path' to 'knowledge_search'."
    )
)
def knowledge_list_structure(
    _project: ProjectContext,
    max_depth: Annotated[
        int,
        Field(default=2, description="Maximum directory nesting level to traverse.")
    ] = 2,
) -> str:

    knowledge_dir_path = _project.knowledge_dir
    if not knowledge_dir_path:
        return "Error: Knowledge directory path is missing in project metadata."

    base_dir = Path(knowledge_dir_path)
    if not base_dir.exists():
        return f"Knowledge directory does not exist at path: {base_dir}"

    ignored = {".git", "__pycache__", ".venv", "node_modules", ".idea", ".vscode"}
    folders = []

    try:
        for path in base_dir.rglob("*"):
            if path.is_dir():
                # Ignore hidden directories or standard dependency/meta folders
                if any(part in ignored or part.startswith(".") for part in path.parts):
                    continue

                # Calculate depth relative to base_dir
                rel_parts = path.relative_to(base_dir).parts
                depth = len(rel_parts)

                if depth <= max_depth:
                    folders.append(path.relative_to(base_dir).as_posix())

        folders.sort()

        if not folders:
            return "The knowledge base root exists but contains no sub-directories."

        formatted_list = ["Available sub-directories in knowledge base:"]
        formatted_list.extend(f"- {f}/" for f in folders)
        return "\n".join(formatted_list)

    except Exception as e:
        return f"Failed to list knowledge directory structure: {e!s}"


@ollama_tool(
    name="knowledge_search",
    description=(
        "Search the internal/local project knowledge base and Markdown files. "
        "Returns matching chunks with their chunk_id, file path, and a short snippet. "
        "To read the full chunk text, call knowledge_fetch_chunk with the returned chunk_id."
    ),
)
def knowledge_search(
    _project: ProjectContext,
    query: Annotated[
        str,
        Field(description="The search query or semantic question to look up in the local database.")
    ],
    sub_path: Annotated[
        str | None,
        Field(default=None, description="Optional sub-directory path to restrict the search scope (e.g. 'docs/guides').")
    ] = None,
    limit: Annotated[
        int,
        Field(default=5, description="Maximum number of search results to return.")
    ] = 5,
) -> str:

    db_path = _project.db_path

    try:
        # Session für die SQLite-Datenbank des aktuellen Projekts öffnen
        session = get_session_by_path(db_path)
        try:
            service = KnowledgeService(db_session=session)
            rows = service.search_hybrid(query=query, sub_path=sub_path, limit=limit)
        finally:
            session.close()

        if not rows:
            return "No matching documentation found in the local knowledge base for this query."

        # Formatierung der Treffer
        formatted_results = []
        for i, row in enumerate(rows, 1):
            content = row["content"] or ""
            clean_content = content.replace("\n", " ").strip()

            snippet = (clean_content[:SNIPPET_LENGTH] + "...") if len(clean_content) > SNIPPET_LENGTH else clean_content
            dist_val = row["distance"]
            dist_str = f"{dist_val:.4f}" if dist_val is not None else "N/A"

            formatted_results.append(
                f"[{i}] Chunk ID: {row['chunk_id']}\n"
                f"File: {row['file_path']} (Section: {row['header_path']})\n"
                f"Distance Score: {dist_str} | Hybrid RRF Score: {row['rrf_score']:.4f}\n"
                f"Snippet: {snippet}\n"
            )

        return "\n".join(formatted_results)

    except Exception as e:
        return f"Knowledge search execution failed: {e!s}"