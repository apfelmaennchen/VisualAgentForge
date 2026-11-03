"""
Visual Agent Forge - Knowledge Sources of a Turn
================================================
Which knowledge files a turn drew on, found in its tool calls: what the
agent read (knowledge_fetch_context_window, knowledge_fetch_chunks, and
what a sub-agent reports with run_sub_agent); only if it read nothing,
the files its searches found (knowledge_search), so hits it did not use
are no "sources" of an answer that read elsewhere.

Shared by the chat (source chips) and run_sub_agent (which reports its
sub-agent's sources in this module's format). The patterns follow the
tools' text; tests/test_tool_knowledge_memory_skills.py runs the real
tools through them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MAX_SOURCES = 6

# knowledge_search: "Chunk ID: 12\nFile: contracts/a.pdf (Section: Payment)"
_HIT = re.compile(r"Chunk ID: (\d+)\nFile: (.+?) \(Section: (.*?)\)\n")
# knowledge_fetch_context_window: "=== CONTEXT (document: a.pdf) ===" and its chunks
_WINDOW = re.compile(r"=== CONTEXT \(document: (.+?)\) ===")
_WINDOW_CHUNK = re.compile(r"--- Chunk ID: (\d+)( \[ANCHOR\])? \| Section: (.*?) ---")
# knowledge_fetch_chunks: "=== a.pdf: chunks 12-18 (7) ===", then "## <section>" lines
_RANGE = re.compile(r"=== (.+?): chunks (\d+)-(\d+) \(\d+\) ===")
_SECTION = re.compile(r"^## (.+)$", re.MULTILINE)
# run_sub_agent: the block format_sources writes
SUB_AGENT_HEADER = "Knowledge the sub-agent used:"
_REPORTED = re.compile(r"^- knowledge/(.+?) \(chunk (\d+)(?:; (.*))?\)$", re.MULTILINE)

READ_TOOLS = ("knowledge_fetch_context_window", "knowledge_fetch_chunks", "run_sub_agent")
SEARCH_TOOL = "knowledge_search"


@dataclass
class Source:
    path: str  # relative to knowledge/
    chunk_id: int  # the chunk to mark: the one read (window anchor, first of a range) or the first hit
    sections: list[str] = field(default_factory=list)

    def add_section(self, section: str) -> None:
        if section and section not in self.sections:
            self.sections.append(section)


def _results(steps: list[dict[str, Any]], names: tuple[str, ...]) -> list[tuple[str, str]]:
    return [
        (str(step.get("name")), str(step.get("result") or ""))
        for step in steps or []
        if isinstance(step, dict) and step.get("type") == "tool" and step.get("name") in names
        and not step.get("is_error")
    ]


def find_sources(steps: list[dict[str, Any]]) -> list[Source]:
    """The knowledge files a turn's tool calls read (else found), in order."""
    found: dict[str, Source] = {}

    def note(path: str, chunk_id: int, sections: list[str]) -> None:
        source = found.setdefault(path, Source(path=path, chunk_id=chunk_id))
        for section in sections:
            source.add_section(section)

    for name, result in _results(steps, READ_TOOLS):
        if name == "run_sub_agent":
            _, _, block = result.rpartition(SUB_AGENT_HEADER)
            if block:
                for path, chunk_id, sections in _REPORTED.findall(block):
                    note(path, int(chunk_id), [s for s in sections.split("; ") if s])
        elif window := _WINDOW.search(result):
            chunks = _WINDOW_CHUNK.findall(result)
            anchor = next((c for c in chunks if c[1]), chunks[0] if chunks else None)
            if anchor:
                note(window.group(1), int(anchor[0]), [anchor[2]])
        elif span := _RANGE.search(result):
            note(span.group(1), int(span.group(2)), _SECTION.findall(result))
    if not found:
        for _, result in _results(steps, (SEARCH_TOOL,)):
            for chunk_id, path, section in _HIT.findall(result):
                note(path, int(chunk_id), [section])
    return list(found.values())[:MAX_SOURCES]


def format_sources(sources: list[Source]) -> str:
    """The block run_sub_agent appends to its answer: the caller's model
    can cite it, the chat turns it into source chips."""
    lines = [SUB_AGENT_HEADER]
    for source in sources:
        sections = "; ".join(source.sections)
        lines.append(f"- knowledge/{source.path} (chunk {source.chunk_id}" + (f"; {sections})" if sections else ")"))
    return "\n".join(lines)
