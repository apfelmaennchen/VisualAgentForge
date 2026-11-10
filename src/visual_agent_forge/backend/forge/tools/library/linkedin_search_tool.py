"""
Visual Agent Forge - LinkedIn X-Ray Search
==========================================
Finds public LinkedIn profiles through a DuckDuckGo "X-ray" query
(site:linkedin.com/in/ + role, company/industry, location), without a
LinkedIn login.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from ddgs import DDGS
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

MAX_RESULTS = 20


def build_query(role: str, industry_or_company: str | None, location: str | None) -> str:
    """X-ray query; quotes in the terms are removed so they cannot break it."""
    terms = [t for t in (role, industry_or_company, location) if t and str(t).strip()]
    quoted = [f'"{str(t).replace(chr(34), "").strip()}"' for t in terms]
    # Exclude job ads and directory pages
    return " ".join(["site:linkedin.com/in/", *quoted, "-job -jobs -dir"])


@ollama_tool(
    category=ToolCategory.WEB,
    name="xray_search_linkedin",
    external_content=True,
    data_note='text: the profiles found, one per line',
    description=(
        "Finds public LinkedIn profiles by role, company or industry and location "
        "(X-ray search via DuckDuckGo, no login), e.g. for lead generation or finding "
        "the right contact person."
    ),
)
def xray_search_linkedin(
    role: Annotated[str, Field(description="Job title or role, e.g. 'Geschäftsführer', 'Head of Sales'")],
    industry_or_company: Annotated[
        str | None, Field(default=None, description="Industry or company, e.g. 'Maschinenbau', 'Siemens'")
    ] = None,
    location: Annotated[
        str | None, Field(default=None, description="City, region or country, e.g. 'Hamburg'")
    ] = None,
    max_results: Annotated[int, Field(default=5, description=f"Number of profiles (1-{MAX_RESULTS})")] = 5,
) -> str:
    if not str(role or "").strip():
        raise ValueError("A role is required.")
    query = build_query(role, industry_or_company, location)
    count = min(max(int(max_results or 5), 1), MAX_RESULTS)
    with DDGS() as ddgs:
        results = list(ddgs.text(query, max_results=count) or [])
    if not results:
        return f"No LinkedIn profiles found (query: {query})."
    profiles = [
        f"[{i}] {r.get('title')}\n• URL: {r.get('href')}\n• Snippet: {r.get('body')}\n"
        for i, r in enumerate(results[:count], 1)
    ]
    return f"{len(profiles)} LinkedIn profile(s) (query: {query}):\n\n" + "\n".join(profiles)
