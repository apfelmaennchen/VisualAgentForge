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


MOVABLE = ("indexed", "queued", "changed", "not_indexed", "failed", "unsupported")


async def move_dialog(api_client: Any, infos: list[KnowledgeFileInfo], folders: list[str],
                      done: Callable[[], Awaitable[None]]) -> None:
    """Moves one or several files into a folder, each with its index
    entries; a file that cannot move (a name taken there) is named, the
    others move."""
    currents = {i.path.rsplit("/", 1)[0] if "/" in i.path else "" for i in infos}
    # The folder all of them are in is no target; with files from several
    # folders every folder is (those already there are reported)
    options = {f: f"knowledge/{f}" if f else "knowledge/" for f in ["", *sorted(folders)]
               if not (len(currents) == 1 and f in currents)}
    title = infos[0].path.rsplit("/", 1)[-1] if len(infos) == 1 else f"{len(infos)} files"
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[460px] max-w-full"):
        ui.label(f"Move {title}").classes("text-sm font-bold")
        ui.label("With their index entries and source URLs: nothing is indexed again.").classes(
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
    moved, failed = [], []
    for info in infos:
        result, err = await api_client.knowledge.move_file(info.path, folder)
        if err or result is None:
            failed.append(f"{info.path}: {err}")
        else:
            moved.append(result.path)
    where = f"knowledge/{folder}" if folder else "knowledge/"
    if moved:
        ui.notify(f"Moved {moved[0] if len(moved) == 1 else f'{len(moved)} files'} to {where}", color="positive")
    if failed:
        # A notification, not a dialog: the button that opened this one is
        # redrawn by the refresh below, and a dialog in it would go with it
        ui.notify(f"{len(failed)} not moved:\n" + "\n".join(failed), color="negative", multi_line=True,
                  timeout=0, close_button="OK", classes="whitespace-pre-line")
    await done()
