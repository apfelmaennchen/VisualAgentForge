"""
Visual Agent Forge - Date and Time Tool
=======================================
Current local date and time of the machine VAF runs on.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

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
)
def get_current_datetime() -> str:
    now = datetime.datetime.now().astimezone()
    offset = now.strftime("%z")
    name = now.tzname() or ""
    zone = f"UTC{offset[:3]}:{offset[3:]}" + (f" ({name})" if name.isalpha() else "")
    return (
        f"Date: {now:%Y-%m-%d} ({now:%A})\n"
        f"Time: {now:%H:%M}\n"
        f"Calendar week: {now.isocalendar().week}\n"
        f"Time zone: {zone}"
    )
