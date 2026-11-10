"""
Visual Agent Forge - File field of a form
=========================================
A form field of type `file` (a flow's start form, a review step's form):
upload a file from this computer, or pick one from the workbench (all
sessions' work folders and `uploads/`). The value is its path in the
workbench; when the run starts (or the answer is sent) the backend copies
it into the run's work folder, where the flow's tools read it
(flow_files.py).

The start form uploads to `uploads/` (the run's folder does not exist
yet); a review step's form uploads straight into the run's folder.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nicegui import ui

UPLOADS = "uploads"  # same as flow_files.UPLOADS (backend)


@dataclass
class FileSource:
    """Where a file field uploads to and lists from: the run's session, or
    none yet (the start form)."""

    api_client: Any
    session_id: Callable[[], str | None] = lambda: None


class FileField:
    def __init__(self, label: str, value: str, source: FileSource) -> None:
        self.source = source
        with ui.row().classes("w-full items-center gap-1 no-wrap"):
            self.input = ui.input(label, value=value or "").props("dense outlined").classes("grow")
            ui.button(icon="upload_file", on_click=self._upload).props("flat round dense color=primary").tooltip(
                "Upload a file from this computer")
            ui.button(icon="folder_open", on_click=self._pick).props("flat round dense color=primary").tooltip(
                "Pick a file of the workbench (copied into the run)")

    @property
    def value(self) -> str:
        return self.input.value

    async def _upload(self) -> None:
        session = self.source.session_id()
        done: list[str] = []
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[420px] max-w-full"):
            ui.label("Upload a file").classes("text-sm font-bold")
            ui.label("Into the run's work folder" if session else
                     f"Into the workbench folder {UPLOADS}/; the run gets a copy").classes("text-xs text-slate-500")

            async def handle(e: Any) -> None:
                content = await e.file.read()
                result, err = await self.source.api_client.files.upload_file(
                    "workbench", e.file.name, content, session_id=session,
                    sub_path=None if session else UPLOADS, timeout=120.0)
                if err or result is None:
                    ui.notify(f"{e.file.name}: {err}", color="negative")
                    return
                done.append(e.file.name if session else f"{UPLOADS}/{e.file.name}")
                dialog.submit(True)

            ui.upload(auto_upload=True, on_upload=handle, label="Drop a file here or click +").props(
                "flat bordered").classes("w-full")
            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
        await dialog
        dialog.delete()
        if done:
            self.input.set_value(done[-1])

    async def _pick(self) -> None:
        chosen: list[str] = []
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-2 w-[460px] max-w-full"):
            title = ui.label("").classes("text-sm font-bold font-mono")
            listing = ui.column().classes("w-full gap-0 max-h-96 overflow-auto")

            async def show(path: str) -> None:
                title.set_text(f"workbench/{path}")
                listing.clear()
                result, err = await self.source.api_client.files.list_folder("workbench", path)
                with listing:
                    if path:
                        parent = path.rsplit("/", 1)[0] if "/" in path else ""
                        ui.button("..", icon="arrow_upward", on_click=lambda p=parent: show(p)).props(
                            "flat dense no-caps align=left").classes("w-full")
                    if err or result is None:
                        ui.label(err or "Not found.").classes("text-xs text-rose-700")
                        return
                    if not result.entries:
                        ui.label("Empty.").classes("text-xs text-slate-500")
                    for entry in result.entries:
                        if entry.is_dir:
                            ui.button(entry.name, icon="folder", on_click=lambda p=entry.path: show(p)).props(
                                "flat dense no-caps align=left color=grey-8").classes("w-full")
                        else:
                            def take(p: str = entry.path) -> None:
                                chosen.append(p)
                                dialog.submit(True)
                            ui.button(entry.name, icon="description", on_click=take).props(
                                "flat dense no-caps align=left color=primary").classes("w-full")

            with ui.row().classes("w-full justify-end"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            await show("")
        await dialog
        dialog.delete()
        if chosen:
            self.input.set_value(chosen[-1])
