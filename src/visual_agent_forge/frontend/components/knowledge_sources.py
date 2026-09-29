"""
Visual Agent Forge - Knowledge Sources
======================================
Under a chat answer: the knowledge files the agent drew on, as chips; a
click opens the file's chunks in the inspector with the one it read marked.

The sources come from the turn's tool calls. What the agent read counts
(knowledge_fetch_context_window, knowledge_fetch_chunks); only if it read
nothing, the files its searches found (knowledge_search), so hits it did
not use are no "sources" of an answer that read elsewhere. The patterns
follow those tools' text (tests/test_tool_knowledge_memory_skills.py runs
the real tools through them).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.event_bus import bus

MAX_SOURCES = 6

# knowledge_search: "Chunk ID: 12\nFile: contracts/a.pdf (Section: Payment)"
_HIT = re.compile(r"Chunk ID: (\d+)\nFile: (.+?) \(Section: (.*?)\)\n")
# knowledge_fetch_context_window: "=== CONTEXT (document: a.pdf) ===" and its chunks
_WINDOW = re.compile(r"=== CONTEXT \(document: (.+?)\) ===")
_WINDOW_CHUNK = re.compile(r"--- Chunk ID: (\d+)( \[ANCHOR\])? \| Section: (.*?) ---")
# knowledge_fetch_chunks: "=== a.pdf: chunks 12-18 (7) ===", then "## <section>" lines
_RANGE = re.compile(r"=== (.+?): chunks (\d+)-(\d+) \(\d+\) ===")
_SECTION = re.compile(r"^## (.+)$", re.MULTILINE)

READ_TOOLS = ("knowledge_fetch_context_window", "knowledge_fetch_chunks")
SEARCH_TOOL = "knowledge_search"


@dataclass
class Source:
    path: str  # relative to knowledge/
    chunk_id: int  # the chunk to mark: the one read (window anchor, first of a range) or the first hit
    sections: list[str] = field(default_factory=list)

    def add_section(self, section: str) -> None:
        if section and section not in self.sections:
            self.sections.append(section)


def _tool_calls(steps: list[dict[str, Any]], names: tuple[str, ...]) -> list[str]:
    return [
        str(step.get("result") or "")
        for step in steps or []
        if isinstance(step, dict) and step.get("type") == "tool" and step.get("name") in names
        and not step.get("is_error")
    ]


def find_sources(steps: list[dict[str, Any]]) -> list[Source]:
    """The knowledge files a turn's tool calls read (else found), in order."""
    found: dict[str, Source] = {}

    def note(path: str, chunk_id: int, section: str) -> None:
        source = found.setdefault(path, Source(path=path, chunk_id=chunk_id))
        source.add_section(section)

    for result in _tool_calls(steps, READ_TOOLS):
        if window := _WINDOW.search(result):
            chunks = _WINDOW_CHUNK.findall(result)
            anchor = next((c for c in chunks if c[1]), chunks[0] if chunks else None)
            if anchor:
                note(window.group(1), int(anchor[0]), anchor[2])
        elif span := _RANGE.search(result):
            sections = _SECTION.findall(result)
            note(span.group(1), int(span.group(2)), sections[0] if sections else "")
            for section in sections[1:]:
                found[span.group(1)].add_section(section)
    if not found:
        for result in _tool_calls(steps, (SEARCH_TOOL,)):
            for chunk_id, path, section in _HIT.findall(result):
                note(path, int(chunk_id), section)
    return list(found.values())[:MAX_SOURCES]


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
