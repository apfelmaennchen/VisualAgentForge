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


SHORTENED = "[shortened from "  # session_history's mark on an outlined tool result


def groups(request: Any) -> list[tuple[str, list[tuple[int, Any]]]]:
    """The messages in parts, each with its heading: the system prompt, each
    earlier turn, this answer. A part holds (number, message) pairs, the
    numbers counting all messages of the call."""
    parts: list[list[tuple[int, Any]]] = []
    key: Any = object()
    for index, message in enumerate(request.messages, start=1):
        here = "system" if message.role == "system" else message.turn
        if here != key:
            parts.append([])
            key = here
        parts[-1].append((index, message))
    named = []
    for items in parts:
        first = items[0][1]
        count = f"{len(items)} message{'s' if len(items) != 1 else ''}"
        if first.role == "system":
            heading = "System prompt"
        elif first.turn is not None:
            outlined = any(SHORTENED in m.content for _, m in items)
            heading = f"Earlier turn {first.turn} · {count}" + (
                " · tool results shortened to outlines" if outlined else " · whole")
        else:
            heading = f"This answer · {count}"
        named.append((heading, items))
    return named


def summary_line(request: Any) -> str:
    """'Sent: the system prompt, 5 earlier turns (12–16), this answer'"""
    turns = request.earlier_turns
    earlier = (f"{len(turns)} earlier turn{'s' if len(turns) != 1 else ''} ({turns[0]}–{turns[-1]})"
               if len(turns) > 1 else f"earlier turn {turns[0]}" if turns else "no earlier turns")
    system = "the system prompt, " if any(m.role == "system" for m in request.messages) else ""
    older = (f" Turns 1–{turns[0] - 1} were not sent (the session history has them)."
             if turns and turns[0] > 1 else "")
    return f"Sent: {system}{earlier}, this answer.{older}"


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
            ui.label(summary_line(request)).classes("text-xs text-slate-600")
            parts = groups(request)
            with ui.column().classes("w-full gap-1 max-h-[65vh] overflow-auto"):
                for number, (heading, items) in enumerate(parts, start=1):
                    # The part of this answer opens; earlier turns stay collapsed, one line each
                    with ui.expansion(heading, value=number == len(parts)).classes(
                            "w-full border rounded-md text-xs font-bold bg-white border-slate-300"):
                        for index, message in items:
                            _message(index, message, opened=index == len(request.messages))
            ui.label("Kept in the running VAF only, for the newest answers; not stored.").classes(
                "text-xs text-slate-400")
        with ui.row().classes("w-full justify-end"):
            ui.button("Close", on_click=dialog.close).props("flat")
    dialog.open()


def _message(index: int, message: Any, opened: bool) -> None:
    colours = ROLE_COLOURS.get(message.role, "bg-white border-slate-200")
    with ui.expansion(message_heading(index, message), value=opened or message.role == "system").classes(
            f"w-full border rounded-md text-xs font-normal {colours}"):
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
