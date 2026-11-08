"""
Visual Agent Forge - The System Prompt as Sent
==============================================
A dialog of the agent inspector: the system prompt a run sends the agent,
built by the backend with the same code as a run (the file's text, saved
or not), as in the chat or as a task / flow step. What VAF adds to the
file (skill lists, the rule on outside content) is listed with the reason,
so nothing the model reads is hidden.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

MODES = {"chat": "In the chat", "task": "As a task or flow step"}


async def show_system_prompt(api_client: Any, text_of: Callable[[], str]) -> None:
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-2 w-[860px] max-w-full"):
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.icon("visibility", color="grey-7")
            ui.label("System prompt as sent").classes("text-sm font-bold")
            ui.space()
            mode = ui.toggle(MODES, value="chat").props("dense no-caps size=sm")
        body = ui.column().classes("w-full gap-2")

        async def show() -> None:
            preview, err = await api_client.agents.system_prompt(text_of(), task=mode.value == "task")
            body.clear()
            with body:
                if err or preview is None:
                    ui.label(f"✘ {err}").classes("text-xs text-red-700")
                    return
                if preview.additions:
                    with ui.column().classes("w-full gap-0 p-2 rounded-md bg-amber-50 border border-amber-200"):
                        ui.label("Added by VAF (not in the agent file):").classes(
                            "text-xs font-semibold text-amber-900")
                        for addition in preview.additions:
                            ui.label(f"• {addition.title}: {addition.reason}").classes("text-xs text-amber-900")
                else:
                    ui.label("All of it comes from the agent file.").classes("text-xs text-slate-600")
                # Raw text, wrapped: exactly what the model reads, not rendered Markdown
                ui.label(preview.prompt).classes(
                    "w-full max-h-[60vh] overflow-auto whitespace-pre-wrap break-words font-mono text-xs "
                    "text-slate-800 bg-slate-50 border border-slate-200 rounded-md p-2")
                if preview.tools:
                    ui.label(f"Sent along with every call, not in this text: the descriptions of "
                             f"{len(preview.tools)} tool(s) ({', '.join(preview.tools)}); "
                             "the tool reference shows them.").classes("text-xs text-slate-500")

        mode.on_value_change(show)
        with ui.row().classes("w-full justify-end"):
            ui.button("Close", on_click=dialog.close).props("flat")
        await show()
    await dialog
    dialog.delete()
