"""
Visual Agent Forge - Fixed web for the builder bench
====================================================
`vaf bench-build`'s *sources* request searches and reads the web, and the
trial of every draft runs those tools for real. Live results change from
run to run, and when every hit wants a captcha the trial reads nothing:
the steps after it get no data, and a flow that loses its URLs passes
unseen (inkling-2-mini, think=low, 2026-11-26). During the bench
`websearch` and `scrape_website` answer from the fixed pages below instead:
the same names, arguments and data, no network.

What the trial meets on the example queries (it runs the search loop on
the first two): five hits after removing the duplicate, among them a
paywall (the page does not load) and a landing page under 2,000
characters, so a right flow keeps three.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

BASE = "https://bench.vaf.example/"


def _article(title: str, subject: str, points: list[str]) -> str:
    """A readable article page: distinct paragraphs, well over 2,000
    characters of text, as trafilatura extracts it."""
    paragraphs = [f"{title}. This article looks at {subject} and what recent studies report about it."]
    for number, point in enumerate(points, 1):
        paragraphs.append(
            f"Finding {number}: {point} The authors describe how they measured this, which groups they "
            f"compared and where their data ends, so that readers can judge how far finding {number} carries "
            f"beyond the people who took part in the study of {subject}. A replication with other "
            f"participants and another method would show whether finding {number} holds.")
    paragraphs.append(f"In sum, the work on {subject} gives a consistent picture with open questions about "
                      "long-term effects, about other countries and about how organisations can act on it.")
    body = "".join(f"<p>{p}</p>\n" for p in paragraphs)
    return f"<html><head><title>{title}</title></head><body><article><h1>{title}</h1>\n{body}</article></body></html>"


PAGES: dict[str, str | None] = {
    f"{BASE}calling-meaning": _article("Calling and meaningful work", "a calling at work", [
        "People who see their work as a calling report more engagement and less intention to leave.",
        "A calling that cannot be lived out goes along with more strain than having none.",
        "Managers who explain the purpose of a task strengthen the sense of calling in their teams.",
        "A calling develops over years; it is rarely found once and kept unchanged.",
        "Income matters less for people with a calling, but it does not stop mattering.",
    ]),
    f"{BASE}paywall-journal": None,  # the server refuses: the loop's on_error has to keep going
    f"{BASE}landing-course": ("<html><body><h1>Find your calling - online course</h1><p>Book now and "
                              "discover your calling in six weeks. Early bird price until Friday.</p>"
                              "</body></html>"),
    f"{BASE}job-crafting-review": _article("Job crafting: a review", "job crafting", [
        "Employees who reshape their tasks, relationships and view of the job report higher work engagement.",
        "Crafting relationships at work helps most where tasks leave little room for change.",
        "Training in job crafting raised engagement for months in several field experiments.",
        "Job crafting can burden colleagues when one person hands tasks on to others.",
        "Crafting the view of one's job, its meaning, works where tasks cannot change at all.",
    ]),
    f"{BASE}crafting-calling-frontiers": _article("Crafting a calling", "job crafting and calling", [
        "Job crafting is one way people make room for a calling in a job that did not start as one.",
        "Those who craft towards their calling report less strain from an unanswered calling.",
        "Teams that discuss crafting openly avoid shifting work onto colleagues unseen.",
        "Older employees craft more by relationships, younger ones more by tasks.",
        "Organisations can allow crafting by setting goals and leaving the way open.",
    ]),
    f"{BASE}work-values-generations": _article("Work values across generations", "generational work values", [
        "Differences in work values between generations are smaller than popular accounts suggest.",
        "Age and career stage explain much of what is called a generational difference.",
        "Leisure is valued somewhat more by younger cohorts, in several countries.",
        "Meaningful work is valued highly across all cohorts studied.",
        "Studies that follow the same people over time find values change with life events.",
    ]),
}

_HIT = {
    f"{BASE}calling-meaning": ("Calling and meaningful work - open access", "Open access study of callings."),
    f"{BASE}paywall-journal": ("The calling paradox (Journal of Careers)", "Subscribe to read the article."),
    f"{BASE}landing-course": ("Find your calling - online course", "Discover your calling in six weeks."),
    f"{BASE}job-crafting-review": ("Job crafting: a review", "A review of job crafting research."),
    f"{BASE}crafting-calling-frontiers": ("Crafting a calling - Frontiers", "How job crafting meets a calling."),
    f"{BASE}work-values-generations": ("Work values across generations", "Do generations differ?"),
}

# The bench's example queries, in its order; another query gets the first list
_RESULTS = {
    "calling career job open access full text": [
        f"{BASE}calling-meaning", f"{BASE}paywall-journal", f"{BASE}landing-course"],
    "job crafting calling frontiersin": [
        f"{BASE}calling-meaning", f"{BASE}job-crafting-review", f"{BASE}crafting-calling-frontiers"],
    "generational differences work values open access": [
        f"{BASE}job-crafting-review", f"{BASE}work-values-generations"],
}


def search(query: str, max_results: int) -> list[dict[str, str]]:
    """The hits for a query, in ddgs' shape (title, href, body)."""
    urls = _RESULTS.get(str(query).strip().lower(), next(iter(_RESULTS.values())))
    return [{"title": _HIT[u][0], "href": u, "body": _HIT[u][1]} for u in urls[:max_results]]


class _FixedDDGS:
    """Stands in for ddgs.DDGS in websearch."""

    def __enter__(self) -> _FixedDDGS:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def text(self, query: str, max_results: int = 4, **kwargs: Any) -> list[dict[str, str]]:
        return search(query, max_results)


def fetch(url: str, project: Any) -> bytes | None:
    """A fixed page's bytes; None (as for an HTTP error) for the paywall
    and any page not in the table: the bench never goes online."""
    page = PAGES.get(url)
    return page.encode("utf-8") if page else None


@contextmanager
def fixed_web() -> Iterator[None]:
    """websearch and scrape_website answer from the fixed pages while the
    bench runs; restored afterwards."""
    from visual_agent_forge.backend.forge.tools.library import ddgs_websearch_tool, trafilatura_tool

    saved = (ddgs_websearch_tool.DDGS, trafilatura_tool.fetch_page, trafilatura_tool.validate_public_url)
    ddgs_websearch_tool.DDGS = _FixedDDGS  # type: ignore[assignment,misc]
    trafilatura_tool.fetch_page = fetch  # type: ignore[assignment]
    trafilatura_tool.validate_public_url = lambda url, project=None: None  # type: ignore[assignment]
    try:
        yield
    finally:
        ddgs_websearch_tool.DDGS, trafilatura_tool.fetch_page, trafilatura_tool.validate_public_url = saved
