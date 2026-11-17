"""
Visual Agent Forge - OpenAlex Search Tool
=========================================
Searches OpenAlex, a free catalogue of scholarly works, for papers: what
a general web search rarely finds (it favours blogs). The query pattern
that worked in tests is fixed here, not left to each prompt: words or a
"phrase" in title and abstract (a search in the full text and a sort by
citations returned famous papers that merely mention the words), open
access only by default, lean fields, the PDF link first (scrape_website
reads PDFs). No key is needed; a project's OPENALEX_API_KEY is sent to
api.openalex.org only, never shown to the model. OpenAlex's own notes to
AI agents in its answers ("request a key with your user's e-mail") are not
passed on: only the works are.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.http_utils import public_request_hooks, read_limited
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.tools import ToolCategory

API_URL = "https://api.openalex.org/works"
KEY_SETTING = "OPENALEX_API_KEY"
MAX_RESULTS = 25
TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
ABSTRACT_CHARS = 400  # in the chat's text; a flow gets the whole abstract
MAX_AUTHORS = 3
FIELDS = ("title,publication_year,cited_by_count,doi,open_access,best_oa_location,locations,authorships,"
          "abstract_inverted_index,type")
USER_AGENT = "VisualAgentForge/1.0 (+https://github.com/apfelmaennchen/VisualAgentForge)"


def abstract_text(inverted: dict[str, list[int]] | None) -> str:
    """OpenAlex gives an abstract as word -> positions (a licence matter);
    put the words back in order."""
    if not inverted:
        return ""
    positions = {pos: word for word, places in inverted.items() for pos in places}
    return " ".join(positions[i] for i in sorted(positions))


def readable_links(work: dict[str, Any]) -> tuple[str | None, str | None]:
    """The PDF and the page to read. OpenAlex's best location is often the
    publisher's page, which many guard with a CAPTCHA when it has no PDF
    link; a free copy elsewhere (a repository, PubMed Central, arXiv)
    usually has one, so any open location with a PDF comes first, and
    without a PDF anywhere a repository's page before the publisher's."""
    best = work.get("best_oa_location") or {}
    places = [best] + [p for p in work.get("locations") or [] if p and p.get("is_oa")]
    pdf = next((p["pdf_url"] for p in places if p.get("pdf_url")), None)
    repository = next((p.get("landing_page_url") for p in places
                       if ((p.get("source") or {}).get("type") == "repository") and p.get("landing_page_url")), None)
    page = best.get("landing_page_url") or (work.get("open_access") or {}).get("oa_url")
    if not pdf and repository and ((best.get("source") or {}).get("type") != "repository"):
        page = repository
    return pdf, page


def work_record(work: dict[str, Any]) -> dict[str, Any]:
    """One work in the tool's fixed shape: every field always there, null
    when OpenAlex has none."""
    best = work.get("best_oa_location") or {}
    source = best.get("source") or {}
    pdf_url, url = readable_links(work)
    authors = [((a.get("author") or {}).get("display_name") or "") for a in work.get("authorships") or []]
    authors = [a for a in authors if a]
    return {
        "title": work.get("title"),
        "year": work.get("publication_year"),
        "cited_by": work.get("cited_by_count"),
        "authors": authors[:MAX_AUTHORS] + (["et al."] if len(authors) > MAX_AUTHORS else []),
        "journal": source.get("display_name"),
        "type": work.get("type"),
        "doi": work.get("doi"),
        "pdf_url": pdf_url,
        "url": url,
        "abstract": abstract_text(work.get("abstract_inverted_index")) or None,
    }


def as_text(query: str, total: int, records: list[dict[str, Any]]) -> str:
    if not records:
        return f"No works in OpenAlex for {query}."
    lines = [f"OpenAlex: {total:,} works for {query}; the first {len(records)}, best matches first."]
    for i, r in enumerate(records, 1):
        abstract = r["abstract"] or "(no abstract)"
        if len(abstract) > ABSTRACT_CHARS:
            abstract = abstract[:ABSTRACT_CHARS] + " …"
        lines.append(
            f"\n[{i}] {r['title']} ({r['year']}; cited {r['cited_by']}x)\n"
            f"Authors: {', '.join(r['authors']) or '-'} | Journal: {r['journal'] or '-'} | Type: {r['type'] or '-'}\n"
            f"PDF: {r['pdf_url'] or '-'} | Page: {r['url'] or '-'} | DOI: {r['doi'] or '-'}\n"
            f"Abstract: {abstract}"
        )
    lines.append("\nRead a paper with scrape_website, the PDF link first.")
    return "\n".join(lines)


@ollama_tool(
    category=ToolCategory.WEB,
    name="openalex_search",
    external_content=True,
    description=(
        "Searches OpenAlex, a free catalogue of scholarly papers, in titles and abstracts: research "
        "a general web search rarely finds. Put a phrase in quotes ('\"career calling\"'); English "
        "terms find most. Returns title, year, citations, authors, journal, abstract and the links "
        "(the PDF first; read it with scrape_website). Open access only unless told otherwise."
    ),
    data_note="{total, results: [{title, year, cited_by, authors, journal, type, doi, pdf_url, url, abstract}]}; "
              "a field OpenAlex has no value for is null",
    read_only=True,
)
def openalex_search(
    _project: ProjectContext,
    query: Annotated[str, Field(description="Words or a \"phrase\" to find in titles and abstracts")],
    max_results: Annotated[int, Field(default=10, description=f"Number of works (1-{MAX_RESULTS})")] = 10,
    year_from: Annotated[int | None, Field(default=None, description="Only works from this year on")] = None,
    open_access_only: Annotated[bool, Field(default=True, description="Only works free to read")] = True,
    reviews_only: Annotated[bool, Field(default=False, description="Only review articles (overviews)")] = False,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("The search query is empty.")
    count = int(max_results or 10)
    if not 1 <= count <= MAX_RESULTS:
        raise ValueError(f"max_results must be between 1 and {MAX_RESULTS}, got {count}.")
    # A comma would end the filter: OpenAlex separates its filters with them
    filters = [f"title_and_abstract.search:{text.replace(',', ' ')}"]
    if open_access_only:
        filters.append("is_oa:true")
    if year_from:
        filters.append(f"publication_year:>{int(year_from) - 1}")
    if reviews_only:
        filters.append("type:review")
    params: dict[str, Any] = {"filter": ",".join(filters), "per_page": count, "select": FIELDS}
    key = _project.get_env(KEY_SETTING) if _project else None
    if key:
        params["api_key"] = key

    with httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT},
                      follow_redirects=False, event_hooks=public_request_hooks(_project)) as client, \
            client.stream("GET", API_URL, params=params) as response:
        body = read_limited(response.iter_bytes(), MAX_RESPONSE_BYTES, deadline_seconds=TIMEOUT_SECONDS * 2)
        status = response.status_code
    try:
        data = httpx.Response(status, content=body).json()
    except ValueError:
        data = {}
    if status >= 400:
        reason = data.get("message") or data.get("error") or body[:200].decode("utf-8", "replace")
        # The key would show in a URL quoted back; OpenAlex's message does not hold it
        raise ValueError(f"OpenAlex answered {status}: {reason}")
    records = [work_record(w) for w in data.get("results") or []]
    total = int((data.get("meta") or {}).get("count") or 0)
    if _json_output:
        return {"total": total, "results": records}
    return as_text(f"'{text}'", total, records)
