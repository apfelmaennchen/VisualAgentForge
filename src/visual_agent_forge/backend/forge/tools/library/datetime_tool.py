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
        "current or recent news, events or information. With the Unix time of now and of "
        "today's start, a timestamp in Unix seconds from an API is dated without converting it: "
        "at or after today's start is today, and its age is the difference (calculator)."
    ),
    data_note='{date, time, weekday, weekday_number (1 = Monday), week, year, month, day, time_zone, tomorrow, saturday, sunday, unix, today_start_unix}; dates as YYYY-MM-DD, saturday/sunday the coming weekend, unix the seconds since 1970 now, today_start_unix those of 00:00 today, local time',
    read_only=True,
)
def get_current_datetime(_json_output: bool = False) -> str | dict[str, Any]:
    now = datetime.datetime.now().astimezone()
    offset = now.strftime("%z")
    name = now.tzname() or ""
    zone = f"UTC{offset[:3]}:{offset[3:]}" + (f" ({name})" if name.isalpha() else "")
    # APIs give times as Unix seconds; a model cannot turn those into a date in
    # its head (market_data wrote 2029-03-30 for a price of that morning,
    # 2026-12-21). Comparing two numbers or subtracting them it can.
    unix = int(now.timestamp())
    # Midnight as local time of its own (on a day the clocks change, its
    # offset is not the one of now)
    today_start = int(datetime.datetime.combine(now.date(), datetime.time()).astimezone().timestamp())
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
            "unix": unix, "today_start_unix": today_start,
        }
    return (
        f"Date: {now:%Y-%m-%d} ({now:%A})\n"
        f"Time: {now:%H:%M}\n"
        f"Calendar week: {now.isocalendar().week}\n"
        f"Time zone: {zone}\n"
        f"Unix time: {unix} (today began at {today_start})"
    )
