"""
Visual Agent Forge - Session History Tools
==========================================
The agent's way back into its own session: the model sees only the last
turns (VAF_HISTORY_TURNS), everything older is found here, by words, turn
numbers or dates, compressed to a few lines per turn, or read in full.
A sub-agent reads its caller's conversation (like the memory tools), so a
summarizing sub-agent can go through a long stretch without filling the
caller's context.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_search import clamp, with_knowledge
from visual_agent_forge.backend.forge.tools.path_resolver import file_session_id
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import session_history
from visual_agent_forge.schemas.tools import ToolCategory

MAX_RESULTS = 20
MAX_WINDOW = 3
MAX_TOTAL_CHARS = 20_000


@ollama_tool(
    category=ToolCategory.AGENT,
    name="session_history_search",
    external_content=True,
    data_note='text: the matching turns, one line each',
    flow_note="A flow has its earlier results as `steps.<id>`; the history adds the turns before the run.",
    description=(
        "Searches the earlier turns of this conversation, also those no longer in your context: "
        "by words ('query'), turn numbers ('first_turn', 'last_turn') or date ('since', 'until': "
        "'today', 'yesterday', '2026-09-24'). Without a query it lists the turns of that range, the "
        "newest last; without anything the last 'limit' turns. Each turn comes compressed: the "
        "request, the tools used, the answer, shortened. Read one in full with session_history_read."
    ),
)
def session_history_search(
    _project: ProjectContext,
    _session_id: str,
    query: Annotated[str, Field(default="", description="Words to find, e.g. 'Miller offer price'")] = "",
    first_turn: Annotated[int | None, Field(default=None, description="From this turn number on")] = None,
    last_turn: Annotated[int | None, Field(default=None, description="Up to this turn number")] = None,
    since: Annotated[str | None, Field(default=None, description="From this date/time on")] = None,
    until: Annotated[str | None, Field(default=None, description="Up to this date/time (a date: that whole day)")] = None,
    limit: Annotated[int, Field(default=5, description=f"Turns to return (1-{MAX_RESULTS})")] = 5,
) -> str:
    count = clamp(limit, 1, MAX_RESULTS, 5)
    session = file_session_id(_session_id)
    turns = with_knowledge(_project, lambda db: session_history.load_turns(
        db, session, first=first_turn, last=last_turn,
        since=session_history.parse_when(since), until=session_history.parse_when(until, end=True),
    ))
    if not turns:
        return "No earlier turns in this session" + (" in that range." if any((first_turn, last_turn, since, until)) else ".")

    if query and query.strip():
        hits = session_history.search(turns, query)[:count]
        if not hits:
            return f"No earlier turn contains '{query}' ({len(turns)} turns searched). Try other words or a date."
        parts = [f"{len(hits)} turn(s) matching '{query}', best first:"]
        for turn, snippet in hits:
            parts.append(f"{session_history.compact(turn)}\n  Found: {snippet}")
        return "\n\n".join(parts)

    shown = turns[-count:]
    header = f"Turns {shown[0].index}-{shown[-1].index} of this session" if len(shown) > 1 else f"Turn {shown[0].index}"
    more = f" ({len(turns) - len(shown)} earlier ones in this range not shown)" if len(turns) > len(shown) else ""
    return "\n\n".join([f"{header}{more}:", *(session_history.compact(t) for t in shown)])


@ollama_tool(
    category=ToolCategory.AGENT,
    name="session_history_read",
    external_content=True,
    data_note='text: the turns, with their messages',
    flow_note="A flow has its earlier results as `steps.<id>`; the history adds the turns before the run.",
    description=(
        "Reads an earlier turn of this conversation in full: the request, every tool call with its "
        "result and the whole answer. 'before'/'after' add the neighbouring turns."
    ),
)
def session_history_read(
    _project: ProjectContext,
    _session_id: str,
    turn: Annotated[int, Field(description="Turn number, from session_history_search")],
    before: Annotated[int, Field(default=0, description=f"Turns before it (0-{MAX_WINDOW})")] = 0,
    after: Annotated[int, Field(default=0, description=f"Turns after it (0-{MAX_WINDOW})")] = 0,
) -> str:
    center = int(turn)
    first = center - clamp(before, 0, MAX_WINDOW, 0)
    last = center + clamp(after, 0, MAX_WINDOW, 0)
    session = file_session_id(_session_id)
    turns = with_knowledge(_project, lambda db: session_history.load_turns(db, session, first=first, last=last))
    if not any(t.index == center for t in turns):
        return f"No finished turn {center} in this session. session_history_search lists the turns."
    parts, total = [], 0
    for item in turns:
        text = session_history.full(item)
        if total + len(text) > MAX_TOTAL_CHARS and parts:
            parts.append(f"[Stopped after {MAX_TOTAL_CHARS:,} characters; read the other turns one by one]")
            break
        parts.append(text)
        total += len(text)
    return "\n\n".join(parts)
