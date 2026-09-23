"""
Visual Agent Forge - Web Page Reader
====================================
Downloads a web page and extracts its main text as Markdown (trafilatura).

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

import trafilatura
from pydantic import Field

from visual_agent_forge.backend.forge.tools.http_utils import validate_url
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

MIN_CHARS, MAX_CHARS = 500, 16_000


@ollama_tool(
    name="scrape_website",
    description=(
        "Reads the main text of a web page (http/https) as Markdown, without menus and "
        "ads. Use it after websearch to read a result in full."
    ),
)
def scrape_website(
    url: Annotated[str, Field(description="Full URL starting with http:// or https://")],
    max_chars: Annotated[
        int, Field(default=4000, description=f"Maximum characters ({MIN_CHARS}-{MAX_CHARS})")
    ] = 4000,
) -> str:
    validate_url(url)
    limit = min(max(int(max_chars or 4000), MIN_CHARS), MAX_CHARS)
    page = trafilatura.fetch_url(url)
    if not page:
        raise ValueError(f"Could not load '{url}' (unreachable, blocked or not HTML).")
    text = trafilatura.extract(page, output_format="markdown", url=url, include_links=False) or ""
    if not text.strip():
        raise ValueError(f"No readable text found on '{url}'.")
    if len(text) > limit:
        return text[:limit] + f"\n\n[Text cut after {limit} of {len(text)} characters; raise max_chars to read more]"
    return text
