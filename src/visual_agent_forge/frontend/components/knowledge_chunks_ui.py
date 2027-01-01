"""
Visual Agent Forge - Knowledge view: chunks
===========================================
A knowledge file's chunks as cards (the Files tab's inspector column, and
a source chip of the chat), and the link to where a file came from.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.dashboard import plural
from visual_agent_forge.schemas.knowledge import FileChunks


def approx_tokens(text: str) -> int:
    # Rough rule for the embeddings tokenizer (about 4 characters per token)
    return max(1, round(len(text) / 4))


def source_link(url: str) -> None:
    """Where a file came from, opened in a new tab (not the row's or card's own click)."""
    ui.link(url, url, new_tab=True).classes("w-full text-xs text-sky-700 truncate block").tooltip(
        f"Taken from {url}").on("click.stop", lambda: None)


def render_chunks(data: FileChunks, selected: int | None) -> None:
    """A file's chunks as cards, the `selected` one marked and scrolled to."""
    sizes = [approx_tokens(c.content) for c in data.chunks]
    ui.label(data.path).classes("text-sm font-bold text-slate-800 break-all")
    if data.source:
        source_link(data.source)
    if not data.chunks:
        ui.label("Not in the index.").classes("text-xs text-slate-500")
        return
    ui.label(
        f"{plural(len(data.chunks), 'chunk')} · ≈ {round(sum(sizes) / len(sizes))} tokens on average, "
        f"{min(sizes)}–{max(sizes)}"
    ).classes("text-xs text-slate-500")
    target = None
    for chunk, tokens in zip(data.chunks, sizes):
        chosen = chunk.id == selected
        with ui.card().classes(
            "w-full p-2 gap-1 shadow-xs " + ("ring-2 ring-sky-400" if chosen else "")
        ) as card:
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.badge(str(chunk.chunk_index), color="primary" if chosen else "grey-6")
                ui.label(chunk.header_path or "(no heading)").classes("text-xs text-slate-600 truncate flex-1")
                ui.label(f"≈ {tokens} tokens · id {chunk.id}").classes("text-[11px] text-slate-400 flex-none")
            ui.label(chunk.content).classes("text-xs text-slate-800 whitespace-pre-wrap break-words")
        if chosen:
            target = card
    if target is not None:
        element_id = target.id
        ui.timer(0.3, lambda: ui.run_javascript(
            f"getHtmlElement({element_id})?.scrollIntoView({{behavior: 'smooth', block: 'center'}})"
        ), once=True)


async def render_source(container: ui.column, api_client: Any, path: str, chunk_id: int | None) -> None:
    """The inspector for a source chip in the chat: the file's chunks, the
    one the agent read marked."""
    container.clear()
    with container:
        with ui.row().classes(
            "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px] no-wrap"
        ):
            with ui.row().classes("items-center gap-2 min-w-0 no-wrap"):
                ui.label("SOURCE").classes("text-xs font-bold text-slate-400 tracking-wider")
                ui.label(f"knowledge/{path}").classes("text-[10px] font-mono text-slate-400 truncate")
            ui.button(icon="close", on_click=lambda: container.set_visibility(False)).props(
                "flat round dense color=grey-7").tooltip("Close panel")
        body = ui.column().classes("w-full flex-1 overflow-y-auto gap-2 items-stretch no-wrap")
    data, err = await api_client.knowledge.chunks(path)
    with body:
        if err or data is None:
            ui.label(err or "No chunks.").classes("text-xs text-rose-600")
            return
        render_chunks(data, chunk_id)
