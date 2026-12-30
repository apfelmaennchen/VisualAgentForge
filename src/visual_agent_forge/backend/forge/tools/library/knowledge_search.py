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
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.knowledge import knowledge_service, language, reranker, sources
from visual_agent_forge.config import settings

SNIPPET_LENGTH = settings.DEFAULT_SNIPPET_LENGTH
MAX_RESULTS = 20
MAX_QUERIES = 4  # the question plus three phrasings: every one is a search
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
    data_note='text: the folders of the knowledge base',
    description=(
        "Lists the folders of the project's knowledge base. Use it before searching to "
        "pass a precise 'sub_path' to knowledge_search."
    ),
    read_only=True,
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
    counts = with_knowledge(_project, knowledge_service.language_counts)
    languages = f"\nLanguages of the documents: {language.summary(counts)}." if counts else ""
    if not folders:
        return "The knowledge base has no sub-folders; search without 'sub_path'." + languages
    folders.sort()
    more = f"\n... and {len(folders) - MAX_FOLDERS} more" if len(folders) > MAX_FOLDERS else ""
    return f"Folders in the knowledge base ({len(folders)}):\n" + "\n".join(f"- {f}/" for f in folders[:MAX_FOLDERS]) + more + languages


def rerank(query: str, candidates: list[dict[str, Any]], count: int, mode: str) -> list[dict[str, Any]]:
    """The candidates reranked (VAF_KNOWLEDGE_RERANK). A model that is not
    there or fails must not cost the agent its search: then the search's
    order stands, and the log says why."""
    try:
        return reranker.by_mode(mode)(query, candidates, count)
    except Exception as err:
        logger.warning(f"Knowledge: reranking ({mode}) failed, the search's order stands: {err}")
        return candidates[:count]


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_search",
    external_content=True,
    description=(
        "Searches the project's knowledge base (hybrid: meaning + keywords). Returns "
        "matching chunks with chunk_id, file, its source (the URL it was taken from, if any), language, "
        "section and a snippet. Read the text around a "
        "hit with knowledge_fetch_context_window. Keywords are only found in the language they are "
        "written in: when the knowledge base has documents in several languages (the result says "
        "which), put the question in each of them into 'alternatives', e.g. query 'EVA duration', "
        "alternatives ['Dauer Außeneinsatz Mondoberfläche']. No fitting hit: search again with other words."
    ),
    data_note='{hits: [{chunk_id, file, source, language, section, score, text}]}, text is the whole chunk; '
              'source: the URL the file was taken from, null for a file that came from none',
    read_only=True,
)
def knowledge_search(
    _project: ProjectContext,
    query: Annotated[str, Field(description="Question or search terms")],
    alternatives: Annotated[
        list[str] | None,
        Field(default=None, description="The same question in the other languages of the documents, "
                                        "or in other words; all are searched and the hits combined"),
    ] = None,
    sub_path: Annotated[
        str | None,
        Field(default=None, description="Optional folder to search in, e.g. 'contracts/2026', "
                                        "or one file, e.g. 'contracts/2026/lease.pdf'"),
    ] = None,
    limit: Annotated[int, Field(default=5, description=f"Number of results (1-{MAX_RESULTS})")] = 5,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    if not str(query or "").strip():
        raise ValueError("The search query is empty.")
    count = clamp(limit, 1, MAX_RESULTS, 5)
    queries = [query, *(alternatives or [])][:MAX_QUERIES]

    mode = settings.KNOWLEDGE_RERANK

    def search(db: Any) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, int], dict[str, str]]:
        if mode == "off":
            rows = knowledge_service.search_queries(db, queries, sub_path=sub_path, limit=count)
        else:
            rows = rerank(query, knowledge_service.search_queries(
                db, queries, sub_path=sub_path, limit=max(count, settings.RERANK_CANDIDATES)), count, mode)
        files = sorted({r["file_path"] for r in rows})
        languages = knowledge_service.file_languages(db, files)
        return rows, languages, knowledge_service.language_counts(db), sources.of(db, files)

    rows, languages, counts, urls = with_knowledge(_project, search)
    if _json_output:
        return {"hits": [
            {"chunk_id": r["chunk_id"], "file": r["file_path"], "source": urls.get(r["file_path"]),
             "language": languages.get(r["file_path"]),
             "section": r["header_path"], "score": round(float(r["rrf_score"]), 4),
             **({"rerank": r["rerank_score"]} if "rerank_score" in r else {}), "text": r["content"] or ""}
            for r in rows
        ]}
    head = ""
    if len(counts) > 1:
        head = f"Languages of the knowledge base: {language.summary(counts)}."
        if not alternatives:
            head += " Keywords only match their own language: add the question in the others as 'alternatives'."
        head += "\n\n"
    if not rows:
        scope = f" in '{sub_path}'" if sub_path else ""
        return f"{head}Nothing found in the knowledge base{scope} for this query."

    results = []
    for index, row in enumerate(rows, 1):
        content = " ".join((row["content"] or "").split())
        snippet = content[:SNIPPET_LENGTH] + ("..." if len(content) > SNIPPET_LENGTH else "")
        lang = languages.get(row["file_path"])
        details = f"Language: {lang} | " if lang else ""
        details += f"Distance: {row['distance']:.4f} | " if row["distance"] is not None else ""
        if row.get("rerank_score") is not None:
            details += f"Rerank: {row['rerank_score']:g}/10 | "
        results.append(
            f"[{index}] Chunk ID: {row['chunk_id']}\n"
            f"File: {row['file_path']} (Section: {row['header_path']})\n"
            + (f"Source: {urls[row['file_path']]}\n" if row["file_path"] in urls else "")
            + f"{details}Score: {row['rrf_score']:.4f}\n"
            f"Snippet: {snippet}\n"
        )
    return head + "\n".join(results)
