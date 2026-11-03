"""
Visual Agent Forge - Date and Time Tool
=======================================
Current local date and time of the machine VAF runs on.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any

import datetime

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory


@ollama_tool(
    category=ToolCategory.AGENT,
    name="get_current_datetime",
    description=(
        "Returns the current date, time, weekday, calendar week and time zone. Use it "
        "first whenever the answer depends on today's date, e.g. before searching for "
        "current or recent news, events or information."
    ),
    data_note='{date, time, weekday, weekday_number (1 = Monday), week, year, month, day, time_zone, tomorrow, saturday, sunday}; dates as YYYY-MM-DD, saturday/sunday the coming weekend',
    read_only=True,
)
def get_current_datetime(_json_output: bool = False) -> str | dict[str, Any]:
    now = datetime.datetime.now().astimezone()
    offset = now.strftime("%z")
    name = now.tzname() or ""
    zone = f"UTC{offset[:3]}:{offset[3:]}" + (f" ({name})" if name.isalpha() else "")
    if _json_output:
        today = now.date()
        saturday = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
        return {
            "date": today.isoformat(), "time": f"{now:%H:%M}", "weekday": f"{now:%A}",
            "weekday_number": today.isoweekday(), "week": today.isocalendar().week,
            "year": today.year, "month": today.month, "day": today.day, "time_zone": zone,
            "tomorrow": (today + datetime.timedelta(days=1)).isoformat(),
            # The coming weekend (this one on a Saturday; next one on a Sunday)
            "saturday": saturday.isoformat(), "sunday": (saturday + datetime.timedelta(days=1)).isoformat(),
        }
    return (
        f"Date: {now:%Y-%m-%d} ({now:%A})\n"
        f"Time: {now:%H:%M}\n"
        f"Calendar week: {now.isocalendar().week}\n"
        f"Time zone: {zone}"
    )
