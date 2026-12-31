"""
Visual Agent Forge - Knowledge view: sources not loaded
=======================================================
The placeholders of a folder (services/knowledge/placeholders.py) as rows
above its files: title, the URL to open in the browser, the error, and
*Upload file* for the file downloaded by hand, which then keeps the URL as
its source. Before, the URL of a source a flow could not load was only in
the run's red boxes.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.dashboard import ago
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES, KnowledgePlaceholderInfo


def placeholder_row(api_client: Any, info: KnowledgePlaceholderInfo, folder: str,
                    done: Callable[[bool], Awaitable[None]]) -> None:
    """One source not loaded; `done(uploaded)` refreshes the view after an
    upload (True: index it) or a removal."""
    with ui.row().classes("w-full items-center gap-2 no-wrap px-1 py-1.5 border-b border-slate-100 bg-amber-50/60"):
        ui.badge("not loaded", color="orange-8").classes("w-24 flex-none justify-center").tooltip(
            "A flow could not load this source. Download the file in your browser and upload it here: "
            "it keeps the URL as its source.")
        with ui.column().classes("gap-0 flex-1 min-w-0 overflow-hidden"):
            where = info.folder[len(folder):].strip("/") if folder and info.folder.startswith(folder) else info.folder
            name = info.title or info.url
            ui.label(f"{where}/ · {name}" if where else name).classes("w-full text-sm text-slate-800 truncate")
            ui.link(info.url, info.url, new_tab=True).classes("w-full text-xs text-sky-700 truncate block").tooltip(
                "Open the source in your browser to download the file")
            if info.error:
                ui.label(info.error).classes("w-full text-xs text-rose-600 truncate").tooltip(info.error)
        ui.label(ago(info.created_at) if info.created_at else "").classes(
            "text-xs text-slate-500 w-20 flex-none text-right whitespace-nowrap").tooltip("not loaded")
        ui.button("Upload file", icon="upload_file",
                  on_click=lambda: upload_dialog(api_client, info, done)).props(
            "flat dense no-caps size=sm color=primary")
        ui.button(icon="delete_outline", on_click=lambda: remove_dialog(api_client, info, done)).props(
            "flat round dense size=sm color=grey-6").tooltip("Remove the placeholder (the source is not wanted)")


async def upload_dialog(api_client: Any, info: KnowledgePlaceholderInfo,
                        done: Callable[[bool], Awaitable[None]]) -> None:
    saved: list[str] = []
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[480px] max-w-full"):
        ui.label("Upload the file of this source").classes("text-sm font-bold")
        ui.label(info.title or info.url).classes("text-sm text-slate-700")
        ui.link(info.url, info.url, new_tab=True).classes("text-xs text-sky-700 break-all")
        ui.label(f"Into knowledge/{info.folder}; it keeps this URL as its source. Indexed are "
                 f"{', '.join(SUPPORTED_SUFFIXES)}. A file of the same name from another source stays; this one then "
                 "gets a free name.").classes(
            "text-xs text-slate-500")

        async def handle(e: Any) -> None:
            content = await e.file.read()
            result, err = await api_client.files.upload_file(
                "knowledge", e.file.name, content, sub_path=info.folder or None, timeout=120.0,
                source_url=info.url)
            if err or result is None:
                ui.notify(f"{e.file.name}: {err}", color="negative")
                return
            path = result["relative_path"].split("/", 1)[-1]  # below knowledge/
            _, err = await api_client.knowledge.fill_placeholder(info.url, path)
            if err:
                ui.notify(f"{path} is saved, but kept no source: {err}", color="warning")
            saved.append(path)
            if result.get("beside"):
                saved.append(result["beside"])
            dialog.submit(True)

        ui.upload(auto_upload=True, on_upload=handle, max_files=1,
                  label="Drop the file here or click +").props("flat bordered").classes("w-full")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
    await dialog
    dialog.delete()
    if saved:
        beside = f" ({saved[1]}, of that name from another source, stays)" if len(saved) > 1 else ""
        ui.notify(f"Saved as knowledge/{saved[0]}{beside}, with its source; indexing starts.", color="positive")
        await done(True)


async def remove_dialog(api_client: Any, info: KnowledgePlaceholderInfo,
                        done: Callable[[bool], Awaitable[None]]) -> None:
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[440px] max-w-full"):
        ui.label("Remove this placeholder?").classes("text-sm font-bold")
        ui.label(f"{info.title or info.url} is no longer listed as waiting for its file. A later Collect "
                 "sources may offer it again.").classes("text-xs text-slate-600")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Remove", on_click=lambda: dialog.submit(True)).props("color=negative")
    confirmed = await dialog
    dialog.delete()
    if not confirmed:
        return
    _, err = await api_client.knowledge.remove_placeholder(info.url)
    if err:
        ui.notify(err, color="negative")
    await done(False)
