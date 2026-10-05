"""
Visual Agent Forge - Weather Stand-in for `vaf bench`
=====================================================
An hourly forecast made up from the place's name: the same place gives the
same numbers on every machine, without network or API key, so `vaf bench`
measures the model and not a weather service. As large as a real hourly
forecast (a row per hour), because tool results are what fills an agent's
context.

Not in the tool library (reference, UI, flows): only `vaf bench` gives it
to its agent (see resolve_tools).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import datetime
import hashlib
import math
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

NAME = "bench_weather_forecast"
MAX_DAYS = 7
_SKY = ("clear", "partly cloudy", "cloudy", "light rain", "rain", "showers")


def _seed(place: str) -> int:
    """The place's name without case, spaces and country ("Munich, Germany"
    as "munich"), hashed: a stable number on every machine."""
    name = place.split(",")[0].strip().lower()
    return int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16)


def daily_highs(place: str, days: int, start: datetime.date | None = None) -> dict[str, float]:
    """The highest temperature of each day (what a correct answer reads from the rows)."""
    highs: dict[str, float] = {}
    for row in _rows(place, days, start):
        day = row[0][:10]
        highs[day] = max(highs.get(day, -100.0), row[1])
    return highs


def _rows(place: str, days: int, start: datetime.date | None = None) -> list[tuple[str, float, float, int, int, str]]:
    seed = _seed(place)
    base = 8 + (seed % 140) / 10  # the place's mean temperature, 8-21.9 °C (to a tenth: rarely a tie)
    start = start or datetime.date.today() + datetime.timedelta(days=1)
    rows = []
    for day in range(days):
        date = start + datetime.timedelta(days=day)
        trend = ((seed >> (day * 3)) % 7) - 3  # warmer or cooler days
        for hour in range(24):
            # coolest at 4 o'clock, warmest at 16 o'clock
            temp = base + trend + 5 * math.sin((hour - 10) / 24 * 2 * math.pi)
            sky = (seed >> ((day * 24 + hour) % 24)) % len(_SKY)
            rain = round(0.4 * sky * ((hour + seed) % 3), 1) if sky >= 3 else 0.0
            wind = 5 + (seed >> (hour % 16)) % 25
            rows.append((f"{date.isoformat()} {hour:02d}:00", round(temp, 1), rain, wind,
                         (seed >> hour) % 40 + 40, _SKY[sky]))
    return rows


@ollama_tool(
    category=ToolCategory.AGENT,
    name=NAME,
    description=(
        "Hourly weather forecast for a city, starting tomorrow: temperature, "
        "precipitation, wind, humidity and sky per hour. Use it for every "
        "weather question; one call per city."
    ),
    read_only=True,
)
def bench_weather_forecast(
    place: Annotated[str, Field(description='The city, e.g. "Hamburg"')],
    days: Annotated[int, Field(description="Days to forecast, 1 to 7")] = 3,
) -> str:
    days = max(1, min(MAX_DAYS, int(days or 3)))
    lines = [f"Hourly forecast for {place.strip()} ({days} days)",
             "time | temperature °C | precipitation mm | wind km/h | humidity % | sky"]
    lines += [" | ".join(str(value) for value in row) for row in _rows(place, days)]
    return "\n".join(lines)
