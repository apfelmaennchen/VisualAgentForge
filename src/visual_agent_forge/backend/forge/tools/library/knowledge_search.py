"""
Visual Agent Forge - Knowledge Base Tools: Structure and Search
===============================================================
Search the project's knowledge base (files in knowledge/, indexed with
markitdown, the chunker and sqlite-vec): hybrid vector + full-text search,
optionally limited to a sub-folder.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, TypeVar

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import knowledge_service
from visual_agent_forge.config import settings

SNIPPET_LENGTH = settings.DEFAULT_SNIPPET_LENGTH
MAX_RESULTS = 20
MAX_FOLDERS = 200
IGNORED_FOLDERS = {"__pycache__", "node_modules", ".git", ".venv", ".idea", ".vscode"}

T = TypeVar("T")


def with_knowledge(project: ProjectContext, action: Callable[[Any], T]) -> T:
    """Runs `action(db)` on its own DB session (closed afterwards)."""
    db = get_session_by_path(project.db_path)
    try:
        return action(db)
    finally:
        db.close()


def clamp(value: int | None, low: int, high: int, default: int) -> int:
    try:
        number = int(value) if value is not None else default
    except (TypeError, ValueError):
        number = default
    return min(max(number, low), high)


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_list_structure",
    description=(
        "Lists the folders of the project's knowledge base. Use it before searching to "
        "pass a precise 'sub_path' to knowledge_search."
    ),
)
def knowledge_list_structure(
    _project: ProjectContext,
    max_depth: Annotated[int, Field(default=2, description="Folder depth to show (1-5)")] = 2,
) -> str:
    base = Path(_project.knowledge_dir).resolve()
    if not base.is_dir():
        return "The knowledge base is empty (no knowledge folder yet)."
    depth_limit = clamp(max_depth, 1, 5, 2)

    folders = []
    for path in base.rglob("*"):
        if not path.is_dir():
            continue
        relative = path.relative_to(base)
        if len(relative.parts) > depth_limit:
            continue
        if any(part in IGNORED_FOLDERS or part.startswith(".") for part in relative.parts):
            continue
        folders.append(relative.as_posix())
    if not folders:
        return "The knowledge base has no sub-folders; search without 'sub_path'."
    folders.sort()
    more = f"\n... and {len(folders) - MAX_FOLDERS} more" if len(folders) > MAX_FOLDERS else ""
    return "Folders in the knowledge base:\n" + "\n".join(f"- {f}/" for f in folders[:MAX_FOLDERS]) + more


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_search",
    description=(
        "Searches the project's knowledge base (hybrid: meaning + keywords). Returns "
        "matching chunks with chunk_id, file, section and a snippet. Read the text around a hit "
        "with knowledge_fetch_context_window. Search in the language of the documents, with words "
        "their text likely uses (a German document: German words, not an English translation of "
        "the question); if no hit fits, search again with other words or synonyms."
    ),
    data_note='{hits: [{chunk_id, file, section, score, text}]}, text is the whole chunk',
)
def knowledge_search(
    _project: ProjectContext,
    query: Annotated[str, Field(description="Question or search terms, in the documents' language")],
    sub_path: Annotated[
        str | None,
        Field(default=None, description="Optional folder to search in, e.g. 'contracts/2026'"),
    ] = None,
    limit: Annotated[int, Field(default=5, description=f"Number of results (1-{MAX_RESULTS})")] = 5,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    if not str(query or "").strip():
        raise ValueError("The search query is empty.")
    count = clamp(limit, 1, MAX_RESULTS, 5)
    rows = with_knowledge(_project, lambda db: knowledge_service.search_hybrid(db, query=query, sub_path=sub_path, limit=count))
    if _json_output:
        return {"hits": [
            {"chunk_id": r["chunk_id"], "file": r["file_path"], "section": r["header_path"],
             "score": round(float(r["rrf_score"]), 4), "text": r["content"] or ""}
            for r in rows
        ]}
    if not rows:
        scope = f" in '{sub_path}'" if sub_path else ""
        return f"Nothing found in the knowledge base{scope} for this query."

    results = []
    for index, row in enumerate(rows, 1):
        content = " ".join((row["content"] or "").split())
        snippet = content[:SNIPPET_LENGTH] + ("..." if len(content) > SNIPPET_LENGTH else "")
        distance = f"Distance: {row['distance']:.4f} | " if row["distance"] is not None else ""
        results.append(
            f"[{index}] Chunk ID: {row['chunk_id']}\n"
            f"File: {row['file_path']} (Section: {row['header_path']})\n"
            f"{distance}Score: {row['rrf_score']:.4f}\n"
            f"Snippet: {snippet}\n"
        )
    return "\n".join(results)
