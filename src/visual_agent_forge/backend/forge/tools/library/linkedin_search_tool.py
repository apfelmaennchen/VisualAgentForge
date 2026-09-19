from typing import Annotated

from ddgs import DDGS
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="xray_search_linkedin",
    description=(
        "Performs a specialized X-Ray search on public LinkedIn profiles to find "
        "decision makers, executives, or specialists by role, industry, company, or location. "
        "Use this for lead generation or key person discovery without a LinkedIn login."
    )
)
def xray_search_linkedin(
    role: Annotated[str, Field(description="Target job title or role (e.g. 'Geschäftsführer', 'Head of Sales', 'Python Developer')")],
    industry_or_company: Annotated[str | None, Field(default=None, description="Industry or specific company name (e.g. 'Maschinenbau', 'Siemens')")] = None,
    location: Annotated[str | None, Field(default=None, description="City, region, or country (e.g. 'Hamburg', 'Berlin')")] = None,
    max_results: Annotated[int, Field(default=5, description="Maximum number of lead profiles to retrieve")] = 5
) -> str:
    """Executes a targeted DuckDuckGo X-Ray search for public LinkedIn profiles."""
    try:
        # X-Ray Syntax aufbauen
        query_parts = ['site:linkedin.com/in/', f'"{role}"']

        if industry_or_company:
            query_parts.append(f'"{industry_or_company}"')

        if location:
            query_parts.append(f'"{location}"')

        # Ausschließen von Stellenanzeigen & Unterseiten
        query_parts.append('-job -jobs -dir')

        full_query = " ".join(query_parts)

        with DDGS() as ddgs:
            results = list(ddgs.text(full_query, max_results=max_results))

        if not results:
            return f"No LinkedIn profiles found for query: '{full_query}'"

        formatted_leads = []
        for i, res in enumerate(results, 1):
            formatted_leads.append(
                f"[{i}] **Lead Profile**\n"
                f"• Title: {res.get('title')}\n"
                f"• URL: {res.get('href')}\n"
                f"• Snippet: {res.get('body')}\n"
            )

        return f"Found {len(formatted_leads)} LinkedIn profiles (Query: `{full_query}`):\n\n" + "\n".join(formatted_leads)

    except Exception as e:
        return f"LinkedIn X-Ray search failed: {e!s}"