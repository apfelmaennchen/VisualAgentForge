from typing import Annotated

import trafilatura
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="scrape_website",
    description=(
        "Extract and convert the text content of a web URL into clean Markdown. "
        "Use this AFTER a websearch to read the full contents of a specific web page or link."
    )
)
def scrape_website(
    url: Annotated[str, Field(description="The full target URL starting with http:// or https://")],
    max_chars: Annotated[int, Field(default=4000, description="Maximum character limit for the extracted text (500 to 16000)")] = 4000
) -> str:
    """Extracts main content from a web page as clean Markdown."""
    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        return f"Error: Unable to fetch or access URL '{url}'."
    
    md = trafilatura.extract(downloaded, output_format="markdown") or ""
    return md[:max_chars] if md else "Error: No readable text content could be extracted from the page."