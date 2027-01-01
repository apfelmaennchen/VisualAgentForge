"""
Visual Agent Forge - Knowledge Base Tool: Add
=============================================
Takes a web page, a file behind a URL or a file of the work folder into
knowledge/ and starts an index update in the background: what the globe
icon and the book icon of the UI do, for an agent (Trico: "take this page
into Knowledge") or a flow (collect sources, file them).

It changes the project, so a call needs a person's approval. A page of the
same title or a file of the same name from another source stays, the new
one gets a free name ('article (arxiv.org).pdf'); publishers call many
PDFs 'article.pdf', and a flow replaced one source by the next unseen.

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
from visual_agent_forge.backend.services.knowledge import placeholders, sources, web_import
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
        "from another source stays, the new one gets a free name; a URL taken before is refused (the answer names its file). A URL that cannot be loaded "
        "(paywall, 403, no text) can leave a placeholder in its folder, where the person uploads the file "
        "by hand; a work file given with its url fills that placeholder."
    ),
    requires_approval=True,
    data_note="{path (in knowledge/), title (of a web page, else null), replaced, beside (a file of that name "
              "from another source that stays, else null), indexing}",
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
    url: Annotated[str | None, Field(
        default=None,
        description="With a work file: the URL it was taken from (e.g. downloaded by hand after a "
                    "placeholder); kept as its source and ends that placeholder",
    )] = None,
    placeholder_if_failed: Annotated[bool, Field(
        default=False,
        description="With a URL that cannot be loaded: leave a placeholder in the folder (shown in Knowledge "
                    "› Files with the URL and the error, where the person uploads the file) and still fail",
    )] = False,
    title: Annotated[str | None, Field(
        default=None, description="The title a placeholder shows (with placeholder_if_failed)",
    )] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    source = str(source or "").strip()
    if not source:
        raise ValueError("Give a URL or a file of the work folder.")
    page_title = None
    if source.lower().startswith(("http://", "https://")):
        if url:
            raise ValueError("url is for a work file; for a URL, give it as the source.")
        is_file = PurePosixPath(urlparse(source).path).suffix.lower() in _FILE_SUFFIXES
        target = (folder if folder is not None else "" if is_file else WEB_FOLDER).strip("/")
        # Taken before is no failure to keep a placeholder for
        sources.refuse_known(_project, source)
        try:
            if is_file:
                # A document behind the URL: into the work folder first, as download_file does
                loaded = download_file(_project, _session_id, url=source, _json_output=True)
                result, indexing = _add_file(_project, _session_id, loaded["files"][0], folder, source)
                # The file alone does not say where it came from (a page names it in its text)
                sources.remember(_project, result.saved[0], source)
            else:
                page, result, indexing = web_import.add(_project, source, target)
                page_title = page.title
        except Exception as exc:
            if not placeholder_if_failed:
                raise
            if target and not resolve_folder(_project, None)[0].joinpath(target).is_dir():
                create_folder(_project, target)  # the placeholder is listed in its folder
            placeholders.note(_project, source, target, title, str(exc) or type(exc).__name__)
            raise RuntimeError(
                f"{exc} · A placeholder waits in knowledge/{target}: download the file by hand and upload it "
                "there in Knowledge › Files (it keeps this URL as its source)."
            ) from exc
    else:
        if url:
            url = url.strip()
            if not url.lower().startswith(("http://", "https://")):
                raise ValueError(f"url must be an http(s) URL, not '{url}'.")
            sources.refuse_known(_project, url)
        result, indexing = _add_file(_project, _session_id, source, folder, url)
        if url:
            sources.remember(_project, result.saved[0], url)

    path, replaced = result.saved[0], bool(result.replaced)
    beside = result.beside[0] if result.beside else None
    if _json_output:
        return {"path": path, "title": page_title, "replaced": replaced, "beside": beside, "indexing": indexing}
    named = f"'{page_title}' " if page_title else ""
    return (f"Saved {named}as knowledge/{path}" + (" (it replaced the file of that name)" if replaced else "")
            + (f" (knowledge/{beside}, of that name from another source, stays)" if beside else "")
            + (". Indexing runs in the background: the search finds it in about a minute." if indexing else
               ". An index update is running; this file is indexed right after it."))


def _add_file(project: ProjectContext, session_id: str, name: str, folder: str | None,
              url: str | None = None) -> tuple[Any, bool]:
    """A work file (the session's, or one of its parents') into knowledge/."""
    path = resolve_read_path(project, session_id, name, check_size=False)
    relative = path.relative_to(workbench_root(project).resolve()).as_posix()
    folder = (folder or "").strip("/")
    if folder and not resolve_folder(project, None)[0].joinpath(folder).is_dir():
        create_folder(project, folder)  # as the web import does; checks the name
    return add_work_file(project, relative, folder, url)
