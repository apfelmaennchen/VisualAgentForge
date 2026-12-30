"""
Visual Agent Forge - Knowledge Base Tool: Add
=============================================
Takes a web page, a file behind a URL or a file of the work folder into
knowledge/ and starts an index update in the background: what the globe
icon and the book icon of the UI do, for an agent (Trico: "take this page
into Knowledge") or a flow (collect sources, file them).

It changes the project, so a call needs a person's approval; a page of the
same title or a file of the same name is replaced, as in the UI.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Annotated, Any
from urllib.parse import urlparse

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.file_download_tool import download_file
from visual_agent_forge.backend.forge.tools.path_resolver import resolve_read_path, workbench_root
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import sources, web_import
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    add_work_file,
    create_folder,
    resolve_folder,
)
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES, WEB_FOLDER
from visual_agent_forge.schemas.tools import ToolCategory

# Behind these a URL is a file to download, not a page to read
_FILE_SUFFIXES = tuple(s for s in SUPPORTED_SUFFIXES if s not in (".html", ".htm"))


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_add",
    description=(
        "Takes a source into the project's knowledge base, so later searches find it: a web page (kept as "
        "Markdown with its headings; Wikipedia with tables and infobox), a file behind a URL (PDF, DOCX, "
        "EPUB, ...) or a file of the work folder (e.g. one attached in the chat). Indexing runs in the "
        "background, search finds it a minute later. A page of the same title or a file of the same name "
        "is replaced; a URL taken before is refused (the answer names its file)."
    ),
    requires_approval=True,
    data_note="{path (in knowledge/), title (of a web page, else null), replaced, indexing}",
)
def knowledge_add(
    _project: ProjectContext,
    _session_id: str,
    source: Annotated[str, Field(description="An http(s) URL, or the name or path of a file in the work folder")],
    folder: Annotated[str | None, Field(
        default=None,
        description=f"Folder in knowledge/, e.g. 'contracts/2026'; default: '{WEB_FOLDER}' for a web page, "
                    "the top level for a file",
    )] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    source = str(source or "").strip()
    if not source:
        raise ValueError("Give a URL or a file of the work folder.")
    title = None
    if source.lower().startswith(("http://", "https://")):
        if PurePosixPath(urlparse(source).path).suffix.lower() in _FILE_SUFFIXES:
            # A document behind the URL: into the work folder first, as download_file does
            sources.refuse_known(_project, source)
            loaded = download_file(_project, _session_id, url=source, _json_output=True)
            result, indexing = _add_file(_project, _session_id, loaded["files"][0], folder)
            # The file alone does not say where it came from (a page names it in its text)
            sources.remember(_project, result.saved[0], source)
        else:
            page, result, indexing = web_import.add(_project, source, WEB_FOLDER if folder is None else folder)
            title = page.title
    else:
        result, indexing = _add_file(_project, _session_id, source, folder)

    path, replaced = result.saved[0], bool(result.replaced)
    if _json_output:
        return {"path": path, "title": title, "replaced": replaced, "indexing": indexing}
    named = f"'{title}' " if title else ""
    return (f"Saved {named}as knowledge/{path}" + (" (it replaced the file of that name)" if replaced else "")
            + (". Indexing runs in the background: the search finds it in about a minute." if indexing else
               ". An index update is running; this file is indexed right after it."))


def _add_file(project: ProjectContext, session_id: str, name: str, folder: str | None) -> tuple[Any, bool]:
    """A work file (the session's, or one of its parents') into knowledge/."""
    path = resolve_read_path(project, session_id, name, check_size=False)
    relative = path.relative_to(workbench_root(project).resolve()).as_posix()
    folder = (folder or "").strip("/")
    if folder and not resolve_folder(project, None)[0].joinpath(folder).is_dir():
        create_folder(project, folder)  # as the web import does; checks the name
    return add_work_file(project, relative, folder)
