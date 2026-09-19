"""
Visual Agent Forge - Geocoding Search Tool
==========================================
Provides forward geocoding capabilities via OpenStreetMap Nominatim.
Converts place names, addresses, and POIs into geographical coordinates
(latitude/longitude) along with structured address details and bounding boxes.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted (Generated via Gemini, refactored, tested and verified manually)
"""

from typing import Annotated

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="geocode_search",
    description=(
        "Converts place names, addresses, landmarks, or POIs into geographical coordinates (latitude/longitude) "
        "and structured address details using OpenStreetMap Nominatim. Use this to locate places on a map."
    )
)
def geocode_search(
    query: Annotated[str, Field(description="Address, place name, or landmark to geocode (e.g., 'Elbphilharmonie Hamburg' or 'Alexanderplatz Berlin')")],
    limit: Annotated[int, Field(default=3, description="Maximum number of location matches to return (1-5)")] = 3,
    country_code: Annotated[str | None, Field(default=None, description="Optional ISO country code to restrict results (e.g., 'de', 'at', 'ch')")] = None
) -> str:
    """Look up coordinates and address details for a given place name via OSM Nominatim."""
    headers = {
        "User-Agent": "VisualAgentForge/1.0 (contact: sof@gmx.de)"
    }

    url = "https://nominatim.openstreetmap.org/search"
    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": min(max(limit, 1), 5)  # Schutz: maximal 5 Ergebnisse
    }

    if country_code:
        params["countrycodes"] = country_code.lower()

    try:
        with httpx.Client(timeout=5.0, headers=headers, follow_redirects=True) as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            results = response.json()

        if not results:
            return f"No location results found for query: '{query}'."

        formatted_results = []
        for i, res in enumerate(results, 1):
            lat = res.get("lat")
            lon = res.get("lon")
            display_name = res.get("display_name")
            category = res.get("category", "")
            place_type = res.get("type", "")

            # Bounding Box für Bereichs-Verständnis
            bbox = res.get("boundingbox", [])
            bbox_str = f"[{bbox[0]}, {bbox[1]}, {bbox[2]}, {bbox[3]}]" if len(bbox) == 4 else "N/A"

            entry = (
                f"[{i}] Place: {display_name}\n"
                f"    Coordinates: Lat {lat}, Lon {lon}\n"
                f"    Type: {category}/{place_type}\n"
                f"    Bounding Box: {bbox_str}"
            )
            formatted_results.append(entry)

        return "\n\n".join(formatted_results)

    except httpx.HTTPError as e:
        return f"Geocoding network request failed: {e!s}"
    except Exception as e:
        return f"Geocoding execution failed: {e!s}"