"""
Visual Agent Forge - Knowledge view: move a file
================================================
The dialog behind a file row's move button: another folder of knowledge/,
and the file goes there with its index entries and source URL (nothing is
indexed again; services/knowledge/knowledge_status.move_file).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.schemas.knowledge import KnowledgeFileInfo


async def move_dialog(api_client: Any, info: KnowledgeFileInfo, folders: list[str],
                      done: Callable[[], Awaitable[None]]) -> None:
    current = info.path.rsplit("/", 1)[0] if "/" in info.path else ""
    options = {f: f"knowledge/{f}" if f else "knowledge/" for f in ["", *sorted(folders)] if f != current}
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[460px] max-w-full"):
        ui.label(f"Move {info.path.rsplit('/', 1)[-1]}").classes("text-sm font-bold")
        ui.label("With its index entries and its source URL: it is not indexed again.").classes(
            "text-xs text-slate-500")
        if not options:
            ui.label("There is no other folder yet; create one with the folder button first.").classes(
                "text-xs text-slate-600")
        target = ui.select(options, label="To folder", with_input=True).props("dense outlined").classes("w-full")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            ui.button("Move", icon="drive_file_move", on_click=lambda: dialog.submit(target.value)).props(
                "color=primary").bind_enabled_from(target, "value", backward=lambda v: v is not None)
    folder = await dialog
    dialog.delete()
    if folder is None:
        return
    result, err = await api_client.knowledge.move_file(info.path, folder)
    if err or result is None:
        ui.notify(f"Not moved: {err}", color="negative")
        return
    ui.notify(f"Moved to knowledge/{result.path}", color="positive")
    await done()
