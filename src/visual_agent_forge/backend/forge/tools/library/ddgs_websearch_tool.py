from typing import Annotated

from ddgs import DDGS
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="websearch", 
    description=(
        "Search the public internet for external information, real-time news, current weather, "
        "or external library docs. Do NOT use this for internal project documentation — "
        "use knowledge_search instead."
    )
)
def websearch(
    query: Annotated[str, Field(description="The search query keywords to look up on DuckDuckGo.")],
    max_results: Annotated[int, Field(default=4000, description="Maximum number of search results")] = 4
) -> str:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        if not results:
            return "No web search results found for this query."
        
        formatted_results = []
        for i, res in enumerate(results, 1):
            formatted_results.append(f"[{i}] Source: {res.get('href')}\nTitle: {res.get('title')}\nSnippet: {res.get('body')}\n")
        return "\n".join(formatted_results)

    except Exception as e:
        return f"Search execution failed: {e!s}"
