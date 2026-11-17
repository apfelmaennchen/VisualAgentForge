"""
Visual Agent Forge - What the Model Got
=======================================
A dialog from the telemetry under an answer: the job's last call to the
model, word for word (system prompt, the history as it was shortened,
tool results, the prompt), with the options and the tools offered. The
backend keeps it in memory for the newest jobs only, so an answer from
before a restart or from `vaf` says so instead.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from typing import Any

from nicegui import ui

ROLE_COLOURS = {"system": "bg-amber-50 border-amber-200", "user": "bg-sky-50 border-sky-200",
                "assistant": "bg-slate-50 border-slate-200", "tool": "bg-emerald-50 border-emerald-200"}


def message_heading(index: int, message: Any) -> str:
    """'3 · tool (read_pdf) · 12,345 characters'"""
    role = message.role + (f" ({message.tool_name})" if message.tool_name else "")
    extras = [f"{len(message.content):,} characters"]
    if message.images:
        extras.append(f"{message.images} image(s), not shown")
    if message.tool_calls:
        extras.append("calls " + ", ".join(c.get("name", "?") for c in message.tool_calls))
    return f"{index} · {role} · " + " · ".join(extras)


async def show_model_request(api_client: Any, job_id: str) -> None:
    request, err = await api_client.jobs.model_request(job_id)
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-2 w-[960px] max-w-full"):
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.icon("visibility", color="grey-7")
            ui.label("What the model got").classes("text-sm font-bold")
        if err or request is None:
            ui.label(f"✘ {err}").classes("text-xs text-red-700")
        else:
            ui.label(
                f"The last of {request.calls} model call(s) of this answer, word for word · {request.model}"
                + (f" · think {request.think}" if request.think is not None else "")
                + (" · answer format (JSON)" if request.json_format else "")
            ).classes("text-xs text-slate-600")
            if request.options:
                ui.label("Options: " + " · ".join(f"{k} {v}" for k, v in request.options.items())).classes(
                    "text-xs text-slate-500")
            if request.tools:
                ui.label(f"Tools offered ({len(request.tools)}), their descriptions sent along: "
                         + ", ".join(request.tools)).classes("text-xs text-slate-500")
            with ui.column().classes("w-full gap-1 max-h-[65vh] overflow-auto"):
                for index, message in enumerate(request.messages, start=1):
                    colours = ROLE_COLOURS.get(message.role, "bg-white border-slate-200")
                    # Collapsed: a long conversation stays scannable; the system prompt and
                    # the newest message open
                    opened = index == len(request.messages) or message.role == "system"
                    with ui.expansion(message_heading(index, message), value=opened).classes(
                            f"w-full border rounded-md text-xs {colours}"):
                        text = message.content
                        if message.thinking:
                            text = f"[thinking]\n{message.thinking}\n[/thinking]\n\n{text}"
                        if message.tool_calls:
                            text += "\n\n" + "\n".join(
                                f"→ {c.get('name')}({json.dumps(c.get('arguments'), ensure_ascii=False)})"
                                for c in message.tool_calls)
                        # Raw text: exactly what the model read, not rendered Markdown
                        ui.label(text or "(empty)").classes(
                            "w-full whitespace-pre-wrap break-words font-mono text-xs text-slate-800 p-2")
            ui.label("Kept in the running VAF only, for the newest answers; not stored.").classes(
                "text-xs text-slate-400")
        with ui.row().classes("w-full justify-end"):
            ui.button("Close", on_click=dialog.close).props("flat")
    dialog.open()
