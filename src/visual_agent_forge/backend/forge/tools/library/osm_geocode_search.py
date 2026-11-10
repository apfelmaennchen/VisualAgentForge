"""
Visual Agent Forge - Geocoding Tool
===================================
Turns place names, addresses and landmarks into coordinates with address
details, using OpenStreetMap Nominatim. Nominatim's usage policy allows at
most one request per second; calls are spaced accordingly.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
import threading
import time
from typing import Annotated, Any

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "VisualAgentForge/1.0 (contact: sof@gmx.de)"
TIMEOUT_SECONDS = 10.0
MIN_INTERVAL_SECONDS = 1.0

_lock = threading.Lock()
_last_request = 0.0


def _wait_for_slot() -> None:
    """At most one Nominatim request per second (usage policy)."""
    global _last_request
    with _lock:
        delay = _last_request + MIN_INTERVAL_SECONDS - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()


def country_codes(value: str | None) -> str | None:
    """'de', 'DE, at' -> 'de,at'; invalid codes are refused."""
    if not value:
        return None
    codes = [c.strip().lower() for c in re.split(r"[,\s]+", value) if c.strip()]
    if not all(re.fullmatch(r"[a-z]{2}", c) for c in codes):
        raise ValueError(f"Invalid country code '{value}': use ISO codes like 'de' or 'de,at'.")
    return ",".join(codes)


@ollama_tool(
    category=ToolCategory.PLACES,
    name="geocode_search",
    external_content=True,
    description=(
        "Finds the coordinates (latitude/longitude) and address of a place name, address, "
        "landmark or POI via OpenStreetMap. Use it before route_planner."
    ),
    data_note="{places: [{name, lat, lon, coords, type}]}, coords as 'lat,lon' for route_planner",
    read_only=True,
)
def geocode_search(
    query: Annotated[str, Field(description="Place, e.g. 'Elbphilharmonie Hamburg' or 'Alexanderplatz Berlin'")],
    limit: Annotated[int, Field(default=3, description="Number of matches (1-5)")] = 3,
    country_code: Annotated[
        str | None, Field(default=None, description="Optional ISO country code(s), e.g. 'de' or 'de,at'")
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("The place to search for is empty.")
    params: dict[str, str | int] = {
        "q": text,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": min(max(int(limit or 3), 1), 5),
    }
    codes = country_codes(country_code)
    if codes:
        params["countrycodes"] = codes

    _wait_for_slot()
    with httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}) as client:
        response = client.get(NOMINATIM_URL, params=params)
        response.raise_for_status()
        results = response.json()
    if _json_output:
        # coords as route_planner takes them
        return {"places": [
            {"name": p.get("display_name"), "lat": float(p["lat"]), "lon": float(p["lon"]),
             "coords": f"{p['lat']},{p['lon']}", "type": f"{p.get('category', '')}/{p.get('type', '')}"}
            for p in results or []
        ]}
    if not results:
        return f"No places found for '{text}'."

    entries = []
    for index, place in enumerate(results, 1):
        box = place.get("boundingbox") or []
        entries.append(
            f"[{index}] {place.get('display_name')}\n"
            f"    Coordinates: {place.get('lat')},{place.get('lon')} (lat,lon)\n"
            f"    Type: {place.get('category', '')}/{place.get('type', '')}"
            + (f"\n    Bounding box: [{', '.join(map(str, box))}]" if len(box) == 4 else "")
        )
    return "\n\n".join(entries)
