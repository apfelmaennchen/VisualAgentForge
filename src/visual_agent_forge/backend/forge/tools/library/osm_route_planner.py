from typing import Annotated, Literal

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="route_planner",
    description=(
        "Calculates routes, distances, and travel times between geographical"
        " coordinates. Defaults to driving (car), but also supports cycling and"
        " walking via the 'mode' parameter. Expects coordinates in"
        " 'latitude,longitude' format (e.g. '53.5511,9.9937'). Use"
        " 'geocode_search' first to convert place names into coordinates."
    ),
)
def route_planner(
    origin_coords: Annotated[
        str,
        Field(
            description=(
                "Starting point coordinates as 'lat,lon' (e.g., '47.7818,9.4797')"
            )
        ),
    ],
    destination_coords: Annotated[
        str,
        Field(
            description=(
                "Destination coordinates as 'lat,lon' (e.g., '53.5511,9.9937')"
            )
        ),
    ],
    mode: Annotated[
        str,
        Field(
            default="driving",
            description=(
                "Transportation mode: 'driving', 'cycling', or 'walking'"
            ),
        ),
    ] = "driving",
    detail_level: Annotated[
        Literal["summary", "overview", "detailed"],
        Field(
            default="overview",
            description=(
                "'summary' (distance/time only), 'overview' (main legs >2km),"
                " 'detailed' (turn-by-turn)"
            ),
        ),
    ] = "overview",
) -> str:
    """Calculates route distance, travel duration, and key segments using OSRM based on coordinates."""
    headers = {"User-Agent": "CrewAIAgent/1.0 (Contact: dev@example.com)"}

    def parse_coords(coords_str: str) -> tuple[float, float]:
        """Hilfsfunktion: Wandelt 'lat,lon' String in ein (lon, lat) Tupel für OSRM um."""
        parts = [p.strip() for p in coords_str.split(",")]
        if len(parts) != 2:
            raise ValueError(
                f"Invalid coordinate format '{coords_str}'. Expected 'lat,lon'."
            )
        lat, lon = float(parts[0]), float(parts[1])
        return lon, lat  # OSRM erwartet Longitude zuerst!

    try:
        # 1. Koordinaten parsen
        try:
            start_lon, start_lat = parse_coords(origin_coords)
            dest_lon, dest_lat = parse_coords(destination_coords)
        except ValueError as ve:
            return f"Input Error: {ve!s}"

        # 2. Profil-Mapping für OSRM
        profile_map = {
            "driving": "driving",
            "car": "driving",
            "cycling": "bike",
            "bike": "bike",
            "walking": "foot",
            "foot": "foot",
        }
        osrm_profile = profile_map.get(mode.lower(), "driving")
        need_steps = detail_level in ["overview", "detailed"]

        # 3. OSRM API Request (Format: {lon1},{lat1};{lon2},{lat2})
        osrm_url = (
            f"http://router.project-osrm.org/route/v1/{osrm_profile}/"
            f"{start_lon},{start_lat};{dest_lon},{dest_lat}"
        )
        osrm_params = {
            "overview": "false",
            "steps": "true" if need_steps else "false",
        }

        with httpx.Client(timeout=5.0, headers=headers) as client:
            response = client.get(osrm_url, params=osrm_params)
            response.raise_for_status()
            route_data = response.json()

        if route_data.get("code") != "Ok" or not route_data.get("routes"):
            return (
                "No route found between coordinates"
                f" ({origin_coords}) and ({destination_coords})."
            )

        route = route_data["routes"][0]

        # Einheiten umrechnen
        distance_km = round(route["distance"] / 1000, 2)
        total_min = int(route["duration"] / 60)
        hours, minutes = divmod(total_min, 60)
        duration_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes} min"

        output = [
            f"=== ROUTE SUMMARY ({mode.upper()}) ===",
            f"Origin Coords: {origin_coords}",
            f"Destination Coords: {destination_coords}",
            f"Total Distance: {distance_km} km",
            f"Estimated Time: {duration_str}\n",
        ]

        # 4. Wegpunkte je nach Granularität filtern
        if need_steps and "legs" in route:
            steps = route["legs"][0].get("steps", [])
            instructions = []

            for step in steps:
                name = step.get("name", "").strip()
                step_dist = round(step.get("distance", 0) / 1000, 2)

                if detail_level == "detailed":
                    maneuver = step.get("maneuver", {}).get("type", "turn")
                    modifier = step.get("maneuver", {}).get("modifier", "")
                    action = f"{maneuver} {modifier}".strip()
                    street = f"onto '{name}'" if name else ""
                    instructions.append(
                        f"- {action.capitalize()} {street} ({step_dist} km)"
                    )

                elif detail_level == "overview":
                    # Nur relevante Hauptabschnitte (z. B. >= 2.0 km)
                    if name and step_dist >= 2.0:
                        instructions.append(
                            f"- Follow '{name}' for {step_dist} km"
                        )

            if instructions:
                output.append(f"Route Segments ({detail_level.upper()}):")
                limit = 25 if detail_level == "detailed" else 10
                output.extend(instructions[:limit])
                if len(instructions) > limit:
                    output.append(
                        f"... and {len(instructions) - limit} more segments."
                    )

        return "\n".join(output)

    except httpx.HTTPError as e:
        return f"Routing request failed: {e!s}"
    except Exception as e:
        return f"Routing calculation failed: {e!s}"