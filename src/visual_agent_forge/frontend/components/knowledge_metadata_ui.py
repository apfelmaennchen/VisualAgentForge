"""
Visual Agent Forge - Knowledge view: metadata
=============================================
A file's title, authors, year, where it appeared and its URL, as the
person checks them (the pencil of a file row), and the note a flow left
('needs attention', from Bibliography's check). The dialog opens at the
left without blocking the page: the file's chunks stay readable in the
inspector column, the title often is in the first one.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.schemas.knowledge import DOCUMENT_KINDS, KnowledgeFileInfo, SaveMetadataRequest


def needs_attention(info: KnowledgeFileInfo) -> bool:
    return bool(info.metadata and info.metadata.attention)


def metadata_lines(info: KnowledgeFileInfo) -> None:
    """Under the file name: a flow's note, and the data a person checked."""
    meta = info.metadata
    if meta is None:
        return
    if meta.attention:
        ui.label(f"⚠ needs attention: {meta.attention}").classes(
            "w-full text-xs text-amber-700 truncate").tooltip(meta.attention)
    if meta.title or meta.authors or meta.year:
        who = ", ".join(meta.authors[:3]) + (" et al." if len(meta.authors) > 3 else "")
        line = " · ".join(part for part in (meta.title, who, meta.year) if part)
        if meta.edited:
            ui.label(f"✎ {line}").classes("w-full text-xs text-slate-600 truncate").tooltip(f"Checked: {line}")
        else:
            ui.label(f"read: {line}").classes("w-full text-xs text-slate-400 truncate").tooltip(
                f"As Bibliography read it, not checked: {line}")


async def metadata_dialog(api_client: Any, info: KnowledgeFileInfo,
                          done: Callable[[], Awaitable[None]]) -> None:
    meta = info.metadata
    # Checked data, or what Bibliography read: the fields start from either
    checked = meta
    changed = False
    with ui.dialog().props("seamless position=left") as dialog, ui.card().classes(
            "p-4 gap-2 w-[460px] max-w-full max-h-[95vh] overflow-y-auto"):
        ui.label("Metadata").classes("text-sm font-bold")
        ui.label(info.path).classes("text-xs font-mono text-slate-500 break-all")
        if meta and meta.attention:
            with ui.row().classes("w-full items-center gap-2 no-wrap p-2 rounded bg-amber-50 border "
                                  "border-amber-200"):
                ui.label(f"⚠ {meta.attention}").classes("text-xs text-amber-800 flex-1")

                async def fine() -> None:
                    nonlocal changed
                    _, err = await api_client.knowledge.metadata_checked(info.path)
                    if err:
                        ui.notify(err, color="negative")
                        return
                    changed = True
                    dialog.submit(True)
                ui.button("Fine as it is", on_click=fine).props("flat dense no-caps size=sm color=amber-9").tooltip(
                    "Ends the note without changing anything")
        if meta and not meta.edited and (meta.title or meta.authors or meta.year):
            ui.label("The fields show what Bibliography read, not checked yet.").classes("text-xs text-slate-600")
        ui.label("The chunks are on the right: the title and authors are usually in the first ones. "
                 "Saved data is what Bibliography takes for this file, no model reads it again.").classes(
            "text-xs text-slate-500")
        title = ui.input("Title", value=checked.title if checked else "").props("dense outlined").classes("w-full")
        authors = ui.textarea("Authors, one per line", value="\n".join(checked.authors) if checked else "").props(
            "dense outlined autogrow").classes("w-full")
        with ui.row().classes("w-full gap-2 no-wrap"):
            year = ui.input("Year", value=checked.year if checked else "").props("dense outlined").classes("w-24")
            kind = ui.select({k: k for k in DOCUMENT_KINDS}, label="Kind",
                             value=(checked.kind if checked else None) or None, clearable=True).props(
                "dense outlined").classes("flex-1")
        published = ui.input("Published in (journal, book, conference, publisher, website)",
                             value=checked.published_in if checked else "").props("dense outlined").classes("w-full")
        doi = ui.input("DOI", value=checked.doi if checked else "", placeholder="10.…").props(
            "dense outlined").classes("w-full")
        url = ui.input("Source URL", value=info.source or "", placeholder="https://… where the file came from").props(
            "dense outlined clearable").classes("w-full")

        async def save() -> None:
            nonlocal changed
            req = SaveMetadataRequest(
                path=info.path, title=title.value, authors=[a for a in (authors.value or "").splitlines()],
                year=year.value, published_in=published.value, doi=doi.value, kind=kind.value, url=url.value)
            _, err = await api_client.knowledge.save_metadata(req)
            if err:
                ui.notify(err, color="negative", multi_line=True)
                return
            changed = True
            dialog.submit(True)

        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Save", icon="save", on_click=save).props("color=primary")
    await dialog
    dialog.delete()
    if changed:
        await done()
