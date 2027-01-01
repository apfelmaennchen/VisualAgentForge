"""
Visual Agent Forge - Knowledge File List Tool
=============================================
The files of the knowledge base, or of one folder in it, each with what VAF
knows about it: the URL it was taken from and when, its language, its
chunks, its first heading. Before, an agent found files only through search
hits, so a reference list or "what do we have on X?" meant guessing queries
until every file had turned up once.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field
from sqlalchemy.orm import Session

from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile, KnowledgeSource
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import placeholders
from visual_agent_forge.backend.services.knowledge.knowledge_status import all_file_statuses, resolve_folder
from visual_agent_forge.schemas.tools import ToolCategory


def _details(db: Session) -> tuple[dict[str, Any], dict[str, str | None], dict[str, str]]:
    """Retrieval dates, languages and first headings of all files (one query each)."""
    retrieved = {path: at for path, at in db.query(KnowledgeSource.file_path, KnowledgeSource.retrieved_at).all()}
    languages = {path: lang for path, lang in db.query(KnowledgeFile.file_path, KnowledgeFile.language).all()}
    headings: dict[str, str] = {}
    # In chunk order: the first chunk under a heading names the document's
    # first heading (often its title); "Root" is the text before any heading
    for path, header in (db.query(ChunkModel.file_path, ChunkModel.header_path)
                         .order_by(ChunkModel.file_path, ChunkModel.chunk_index).all()):
        if path in headings or not header or header == "Root":
            continue
        headings[path] = header.split(" > ")[0].strip()
    return retrieved, languages, headings


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_list_files",
    description=(
        "Lists the files of the project's knowledge base, or of one folder in it, with what is known "
        "about each: the URL it was taken from and when, its language, its number of chunks, its first "
        "heading (often the title) and its status (indexed, not yet indexed, failed …). For an overview "
        "of the sources, a reference list or to pick files to read; to find passages use knowledge_search. "
        "Also the sources that could not be loaded, waiting for a file the person uploads, and the "
        "bibliographic data a person checked (title, authors, year …), which is more reliable than a reading."
    ),
    data_note="{folder, files: [{path, status, source, retrieved_at, language, chunks, first_heading, "
              "checked: {title, authors, year, published_in, doi, kind}, attention}], "
              "not_loaded: [{url, folder, title, error}]}: path relative to knowledge/; source and "
              "retrieved_at null for a file taken from no URL; first_heading null when the text has none; "
              "checked: the data a person saved in Knowledge › Files (its fields null or [] when left "
              "empty), null when nobody did; attention: why a flow marked the file for a look, else null; "
              "not_loaded: placeholders of sources that could not be loaded (no file yet), title null when "
              "none was given; both for the folder and its sub-folders",
    read_only=True,
    # Headings are the documents' own words
    external_content=True,
)
def knowledge_list_files(
    _project: ProjectContext,
    folder: Annotated[str, Field(default="", description="Folder in knowledge/, e.g. 'papers'; empty for all")] = "",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    _, relative = resolve_folder(_project, folder)
    prefix = f"{relative}/" if relative else ""
    infos = [f for f in all_file_statuses(_project) if f.path.startswith(prefix)]
    retrieved, languages, headings = with_knowledge(_project, _details)
    files = [
        {
            "path": f.path,
            "status": f.status,
            "source": f.source,
            "retrieved_at": retrieved[f.path].date().isoformat() if f.source and retrieved.get(f.path) else None,
            "language": languages.get(f.path),
            "chunks": f.chunks,
            "first_heading": headings.get(f.path),
            "checked": (f.metadata.model_dump(include={"title", "authors", "year", "published_in", "doi", "kind"})
                        if f.metadata and f.metadata.edited else None),
            "attention": f.metadata.attention if f.metadata else None,
        }
        for f in infos
    ]
    not_loaded = [{"url": p.url, "folder": p.folder, "title": p.title, "error": p.error}
                  for p in placeholders.listed(_project, relative)]
    if _json_output:
        return {"folder": relative, "files": files, "not_loaded": not_loaded}
    if not files and not not_loaded:
        where = f"the folder '{relative}'" if relative else "the knowledge base"
        return f"No files in {where}."
    lines = [f"{len(files)} files in {f'knowledge/{relative}' if relative else 'knowledge/'}:"]
    for f in files:
        facts = [f["status"], f"{f['chunks']} chunks"] + ([f["language"]] if f["language"] else [])
        line = f"- {f['path']} ({', '.join(facts)})"
        if f["first_heading"]:
            line += f": {f['first_heading']}"
        if f["checked"]:
            c = f["checked"]
            who = "; ".join(c["authors"]) if c["authors"] else "no authors"
            line += f"\n  Checked: {c['title'] or '(no title)'} ({who}, {c['year'] or 'n.d.'})"
        if f["attention"]:
            line += f"\n  Needs attention: {f['attention']}"
        if f["source"]:
            line += f"\n  Source: {f['source']}" + (f", retrieved {f['retrieved_at']}" if f["retrieved_at"] else "")
        lines.append(line)
    if not_loaded:
        lines.append(f"\n{len(not_loaded)} sources not loaded, waiting for a file uploaded by hand in "
                     "Knowledge › Files:")
        for p in not_loaded:
            name = f"{p['title']}: " if p["title"] else ""
            lines.append(f"- {name}{p['url']} (in knowledge/{p['folder']}; {p['error'] or 'no error kept'})")
    return "\n".join(lines)
