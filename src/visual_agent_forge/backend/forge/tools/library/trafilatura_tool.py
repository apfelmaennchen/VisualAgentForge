"""
Visual Agent Forge - Web Page Reader
====================================
Downloads a web page and extracts its main text as Markdown (trafilatura);
a PDF behind the URL (an article's full text, an OpenAlex link) is read as
the knowledge base reads PDFs (pymupdf4llm), not refused as unreadable.
The page is fetched with httpx, so only public hosts are reached, redirects
included (see http_utils), and the download is size-limited.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated

import httpx
import trafilatura
from pydantic import Field

from visual_agent_forge.backend.forge.tools.http_utils import (
    public_request_hooks,
    read_limited,
    validate_public_url,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

MIN_CHARS, MAX_CHARS = 500, 16_000
MAX_PAGE_BYTES = 5 * 1024 * 1024
TIMEOUT_SECONDS = 20
# A browser-like agent: many sites refuse unknown clients
USER_AGENT = "Mozilla/5.0 (compatible; VisualAgentForge/1.0; +https://github.com/apfelmaennchen/VisualAgentForge)"


def fetch_page(url: str, project: ProjectContext | None) -> bytes | None:
    """The page's bytes, or None if the server answers with an error."""
    with httpx.Client(
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        event_hooks=public_request_hooks(project),
    ) as client, client.stream("GET", url) as response:
        if response.status_code >= 400:
            return None
        return read_limited(response.iter_bytes(), MAX_PAGE_BYTES, deadline_seconds=TIMEOUT_SECONDS * 2)


def pdf_text(data: bytes) -> str:
    """A downloaded PDF as Markdown, headings kept, as the knowledge base reads it."""
    # Imported here: the knowledge stack (pymupdf, OCR) loads only when a PDF comes
    from visual_agent_forge.backend.services.knowledge import file_text

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.pdf"
        path.write_bytes(data)
        return file_text.to_markdown(path)


def is_pdf(data: bytes) -> bool:
    return data.lstrip()[:5] == b"%PDF-"


@ollama_tool(
    category=ToolCategory.WEB,
    name="scrape_website",
    external_content=True,
    data_note="text: the page's main text (cut at max_chars, with a note)",
    description=(
        "Reads the main text of a web page (http/https) as Markdown, without menus and "
        "ads; a PDF behind the URL is read too. Use it after websearch to read a result in full."
    ),
    read_only=True,
)
def scrape_website(
    _project: ProjectContext,
    url: Annotated[str, Field(description="Full URL starting with http:// or https://")],
    max_chars: Annotated[
        int, Field(default=4000, description=f"Maximum characters ({MIN_CHARS}-{MAX_CHARS})")
    ] = 4000,
) -> str:
    validate_public_url(url, _project)
    limit = min(max(int(max_chars or 4000), MIN_CHARS), MAX_CHARS)
    page = fetch_page(url, _project)
    if not page:
        raise ValueError(f"Could not load '{url}' (unreachable, blocked or not HTML).")
    if is_pdf(page):
        text = pdf_text(page)
    else:
        text = trafilatura.extract(page, output_format="markdown", url=url, include_links=False) or ""
    if not text.strip():
        raise ValueError(f"No readable text found on '{url}'.")
    if len(text) > limit:
        return text[:limit] + f"\n\n[Text cut after {limit} of {len(text)} characters; raise max_chars to read more]"
    return text
