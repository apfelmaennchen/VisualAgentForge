"""
Visual Agent Forge - Knowledge Source Chips
===========================================
Under a chat answer: the knowledge files the agent drew on (see
schemas/knowledge_sources.py), as chips; a click opens the file's chunks
in the inspector with the one it read marked.
"""

from __future__ import annotations

from nicegui import ui

from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.schemas.knowledge_sources import Source


def open_source(source: Source) -> None:
    bus.emit("open_inspector", {"mode": "knowledge_source", "path": source.path, "chunk_id": source.chunk_id})


def render_source_chips(sources: list[Source]) -> None:
    """One chip per knowledge file the answer drew on."""
    if not sources:
        return
    with ui.row().classes("w-full items-center gap-1"):
        ui.label("Sources").classes("text-[11px] text-slate-500 mr-1")
        for source in sources:
            tip = source.path + ("\n" + "\n".join(source.sections) if source.sections else "")
            ui.chip(source.path.rsplit("/", 1)[-1], icon="menu_book",
                    on_click=lambda _, s=source: open_source(s)).props(
                "dense clickable outline color=teal"
            ).classes("text-xs").tooltip(tip)
