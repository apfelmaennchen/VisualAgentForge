"""
Visual Agent Forge - Web Search Tool
====================================
Searches the public web with DuckDuckGo (no API key needed).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

from ddgs import DDGS
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

MAX_RESULTS = 10


@ollama_tool(
    category=ToolCategory.WEB,
    name="websearch",
    external_content=True,
    description=(
        "Searches the public internet (DuckDuckGo) for current or external information: "
        "news, facts, companies, documentation. Returns links with title and snippet; read "
        "a page with scrape_website. For the project's own documents use knowledge_search."
    ),
    data_note="{results: [{title, url, snippet}]}",
    read_only=True,
)
def websearch(
    query: Annotated[str, Field(description="Search terms")],
    max_results: Annotated[int, Field(default=4, description=f"Number of results (1-{MAX_RESULTS})")] = 4,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("The search query is empty.")
    count = min(max(int(max_results or 4), 1), MAX_RESULTS)
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(text, max_results=count) or [])
    except DDGSException as err:
        # The library raises when nothing is found: that is an answer (an
        # empty list), not an error; a rate limit or timeout stays one
        if isinstance(err, (RatelimitException, TimeoutException)) or "no results" not in str(err).lower():
            raise
        results = []
    if _json_output:
        return {"results": [{"title": r.get("title"), "url": r.get("href"), "snippet": r.get("body")}
                            for r in results[:count]]}
    if not results:
        return f"No web results for '{text}'."
    return "\n".join(
        f"[{i}] Source: {r.get('href')}\nTitle: {r.get('title')}\nSnippet: {r.get('body')}\n"
        for i, r in enumerate(results[:count], 1)
    )
