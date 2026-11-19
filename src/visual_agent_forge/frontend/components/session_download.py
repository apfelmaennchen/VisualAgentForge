"""
Visual Agent Forge - A Session as JSON
======================================
The whole session as the API gives it (GET .../history with max_turns=0):
every turn with its steps and telemetry, for a look outside VAF or to get
back what a turn wrote. From the chat's top bar and from Dashboard ›
Sessions (archived sessions and a flow's sub-sessions too).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from typing import Any

from nicegui import ui


def download_name(session_id: str) -> str:
    """'flow-x/summarize_0' -> 'session_flow-x_summarize_0.json': a sub-session's
    '/' is no part of a file name."""
    return "session_" + "".join(c if c.isalnum() or c in "-_." else "_" for c in session_id) + ".json"


async def download_session(api_client: Any, session_id: str, sub_sessions: list[str] | None = None) -> None:
    """`sub_sessions` (Dashboard › Sessions knows them): a flow run's loop
    iterations and sub-agents come along under `sub_sessions`, each as the
    API gives it; a flow run's own session may hold no turn at all."""
    messages, err = await api_client.sessions.fetch_history(session_id, max_turns=0, timeout=60.0)
    if err:
        ui.notify(f"Could not download the session: {err}", color="negative")
        return
    data: dict[str, Any] = {"session_id": session_id, "messages": messages}
    if sub_sessions:
        subs = []
        for sub_id in sub_sessions:
            sub_messages, err = await api_client.sessions.fetch_history(sub_id, max_turns=0, timeout=60.0)
            if err:
                ui.notify(f"Could not download the sub-session {sub_id}: {err}", color="negative")
                return
            subs.append({"session_id": sub_id, "messages": sub_messages})
        data["sub_sessions"] = subs
    if not messages and not any(sub["messages"] for sub in data.get("sub_sessions", [])):
        ui.notify(f"Session '{session_id}' has no turns yet.", color="warning")
        return
    content = json.dumps(data, ensure_ascii=False, indent=2)
    ui.download.content(content, download_name(session_id), "application/json")
