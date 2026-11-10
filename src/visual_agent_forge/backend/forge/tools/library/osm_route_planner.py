"""
Visual Agent Forge - Route Planner
==================================
Distance, travel time and route segments between two coordinates, by car,
bike or on foot, using the OSRM servers of FOSSGIS (routing.openstreetmap.de),
which provide a separate profile per mode. (The OSRM demo server only
knows cars, so bike and foot routes there were silently car routes.)

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

ROUTING_URL = "https://routing.openstreetmap.de/routed-{profile}/route/v1/driving/{coords}"
USER_AGENT = "VisualAgentForge/1.0 (contact: sof@gmx.de)"
TIMEOUT_SECONDS = 15.0

PROFILES = {
    "driving": "car", "car": "car", "drive": "car",
    "cycling": "bike", "bike": "bike", "bicycle": "bike",
    "walking": "foot", "foot": "foot", "walk": "foot",
}


def parse_coordinates(value: str) -> tuple[float, float]:
    """'53.5511, 9.9937' -> (lat, lon), with range checks."""
    parts = [p.strip() for p in str(value).replace(";", ",").split(",")]
    if len(parts) != 2:
        raise ValueError(f"Invalid coordinates '{value}': expected 'lat,lon', e.g. '53.5511,9.9937'.")
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except ValueError:
        raise ValueError(f"Invalid coordinates '{value}': expected numbers 'lat,lon'.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Coordinates '{value}' are out of range (lat -90..90, lon -180..180).")
    return lat, lon


def format_duration(seconds: float) -> str:
    minutes = int(round(seconds / 60))
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


@ollama_tool(
    category=ToolCategory.PLACES,
    name="route_planner",
    external_content=True,
    description=(
        "Calculates distance, travel time and route segments between two coordinates "
        "('lat,lon', e.g. '53.5511,9.9937') by car (default), bike or on foot. Use "
        "geocode_search first to turn place names into coordinates."
    ),
    data_note="{distance_km, duration_min, duration ('1 h 5 min'), mode}",
    read_only=True,
)
def route_planner(
    origin_coords: Annotated[str, Field(description="Start as 'lat,lon', e.g. '47.7818,9.4797'")],
    destination_coords: Annotated[str, Field(description="Destination as 'lat,lon', e.g. '53.5511,9.9937'")],
    mode: Annotated[str, Field(default="driving", description="'driving', 'cycling' or 'walking'")] = "driving",
    detail_level: Annotated[
        Literal["summary", "overview", "detailed"],
        Field(default="overview", description="'summary' (distance/time), 'overview' (main roads), 'detailed' (turn by turn)"),
    ] = "overview",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    profile = PROFILES.get(str(mode or "driving").strip().lower())
    if profile is None:
        raise ValueError(f"Unknown mode '{mode}': use 'driving', 'cycling' or 'walking'.")
    start_lat, start_lon = parse_coordinates(origin_coords)
    end_lat, end_lon = parse_coordinates(destination_coords)
    with_steps = detail_level in ("overview", "detailed")

    url = ROUTING_URL.format(profile=profile, coords=f"{start_lon},{start_lat};{end_lon},{end_lat}")
    with httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}) as client:
        response = client.get(url, params={"overview": "false", "steps": str(with_steps).lower()})
        response.raise_for_status()
        data = response.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        if _json_output:
            raise ValueError(f"No {mode} route found between {origin_coords} and {destination_coords}.")
        return f"No {mode} route found between {origin_coords} and {destination_coords}."

    route = data["routes"][0]
    if _json_output:
        return {"distance_km": round(route["distance"] / 1000, 1), "duration_min": round(route["duration"] / 60),
                "duration": format_duration(route["duration"]), "mode": str(mode or "driving").strip().lower()}
    output = [
        f"Route ({profile}) from {origin_coords} to {destination_coords}",
        f"Distance: {route['distance'] / 1000:.1f} km",
        f"Travel time: {format_duration(route['duration'])}",
    ]
    if with_steps:
        segments = []
        for step in (route.get("legs") or [{}])[0].get("steps", []):
            name = (step.get("name") or "").strip()
            km = step.get("distance", 0) / 1000
            if detail_level == "detailed":
                maneuver = step.get("maneuver", {})
                action = f"{maneuver.get('type', 'continue')} {maneuver.get('modifier', '')}".strip()
                segments.append(f"- {action.capitalize()}{f' onto {name}' if name else ''} ({km:.1f} km)")
            elif name and km >= 2.0:
                segments.append(f"- {name}: {km:.1f} km")
        limit = 25 if detail_level == "detailed" else 10
        if segments:
            output.append(f"\nSegments ({detail_level}):")
            output += segments[:limit]
            if len(segments) > limit:
                output.append(f"... and {len(segments) - limit} more")
    return "\n".join(output)
