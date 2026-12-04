"""
Visual Agent Forge - Session History
====================================
The earlier turns of a session, for the agent itself: the model gets the
last VAF_HISTORY_TURNS to twice as many turns (`window`), whole while they
fit in VAF_HISTORY_CONTEXT_SHARE of its context (beyond that older tool
results become outlines); older turns stay in the database and are found
with the session_history tools: by words, turn numbers or dates, each turn
compressed to a few lines, or read in full.

Ollama reuses what it read for the last call up to the first token that
differs, so the history the model gets changes in steps, not every turn:
the window's start moves VAF_HISTORY_TURNS turns at once, and the turns it
had then (its settled block) are shortened only then. Between the steps
each prompt is the previous one plus the new turn, and Ollama reads only
that; a window that slid by one turn made it read the whole history again
on every prompt (25,000 tokens: about 25 s with gemma4:26b, 70 s with
inkling-2-mini, two minutes with qwen3.8:27b).

"Compressed" means shortened, not summarized by a model: instant, and
nothing is lost, the full turn is one tool call away.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from visual_agent_forge.backend.models.chat import SessionTurn

PROMPT_CHARS = 200  # of a compressed turn
ANSWER_CHARS = 300
RESULT_CHARS = 2_000  # per tool result of a turn read in full
OUTLINE_CHARS = 1_000  # what an older tool result keeps when the history must shrink
OUTLINE_LINE_CHARS = 160  # of each heading or list line kept in an outline
# Characters per token, for the estimate of the history's size: German and
# English prose run at about 4, JSON and code lower; erring low shortens a
# little early rather than overflowing the context
CHARS_PER_TOKEN = 3.5
# Ollama's num_ctx when an agent sets none (VAF cannot ask the server)
UNSET_CONTEXT = 4096
SNIPPET_CHARS = 80  # on each side of a search hit

# Skill instructions: a cut-off procedure misleads more than none (the
# model sees it "has" the skill and follows half of it)
SKILL_TOOLS = ("load_skill_profile", "load_skill_resource")
SKILL_LEFT_OUT = "[Skill instructions of an earlier turn, left out here: load the skill again when you need it.]"
# Tools that show a current state: an older result of theirs may be out
# of date, so its shortened form says how to get the state now
STATE_TOOLS = ("list_flows", "get_flow_run", "list_files", "knowledge_list_structure", "imap_list_folders",
               "memory_list_keys", "flow_building_blocks", "get_current_datetime")
_FRAME = re.compile(r"\A(<external_data[^>]*>\n)(.*)(\n</external_data>)\Z", re.DOTALL)
_LIST_LINE = re.compile(r"^(?:[-*•]|\d+[.)])\s")


@dataclass
class ToolUse:
    name: str
    args: dict[str, Any]
    result: str


@dataclass
class Turn:
    index: int
    at: datetime  # local time
    prompt: str
    answer: str
    status: str
    tools: list[ToolUse] = field(default_factory=list)
    script: bool = False  # a script step of a flow, not a request and an answer


# --- reading turns ---------------------------------------------------------------


def load_turns(
    db: Session,
    session_id: str,
    first: int | None = None,
    last: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[Turn]:
    """Finished turns of the session in order, optionally within turn numbers
    and times. A turn still running (e.g. the current one) is not history yet."""
    query = (
        select(SessionTurn)
        .where(SessionTurn.session_id == session_id)
        .options(selectinload(SessionTurn.messages))
        .order_by(SessionTurn.turn_index)
    )
    if first is not None:
        query = query.where(SessionTurn.turn_index >= first)
    if last is not None:
        query = query.where(SessionTurn.turn_index <= last)
    if since is not None:
        query = query.where(SessionTurn.created_at >= since.astimezone(timezone.utc))
    if until is not None:
        query = query.where(SessionTurn.created_at < until.astimezone(timezone.utc))
    turns = [_turn(row) for row in db.scalars(query).all()]
    return [t for t in turns if t.status != "running"]


def turn_count(db: Session, session_id: str) -> int:
    return db.scalar(select(func.count(SessionTurn.id)).where(SessionTurn.session_id == session_id)) or 0


def _turn(row: SessionTurn) -> Turn:
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    turn = Turn(index=row.turn_index, at=created.astimezone(), prompt="", answer="", status="completed")
    for message in row.messages:
        if message.role == "user":
            turn.prompt = message.content or ""
        elif message.role == "script":
            turn.script, turn.answer = True, message.content or ""
        elif message.role == "assistant":
            turn.status = message.status or "completed"
            steps = _steps(message.steps_json)
            turn.tools = [
                ToolUse(str(s.get("name", "?")), s.get("args") or {}, str(s.get("result", "")))
                for s in steps if s.get("type") == "tool"
            ]
            turn.answer = message.content or next(
                (s.get("content", "") for s in reversed(steps) if s.get("type") in ("content", "text")), ""
            )
    return turn


def _steps(raw: str | None) -> list[dict[str, Any]]:
    try:
        steps = json.loads(raw or "[]")
    except ValueError:
        return []
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


# --- rendering -------------------------------------------------------------------------


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _heading(turn: Turn) -> str:
    status = "" if turn.status == "completed" else f" · {turn.status}"
    return f"Turn {turn.index} · {turn.at:%Y-%m-%d %H:%M}{status}"


def compact(turn: Turn) -> str:
    """A turn in a few lines: what was asked, which tools ran, what came out."""
    lines = [_heading(turn)]
    if turn.script:
        lines.append(f"  Script: {_short(turn.answer, ANSWER_CHARS)}")
        return "\n".join(lines)
    lines.append(f"  User: {_short(turn.prompt, PROMPT_CHARS)}")
    if turn.tools:
        counts: dict[str, int] = {}
        for use in turn.tools:
            counts[use.name] = counts.get(use.name, 0) + 1
        lines.append("  Tools: " + ", ".join(f"{n} ×{c}" if c > 1 else n for n, c in counts.items()))
    lines.append(f"  Answer: {_short(turn.answer, ANSWER_CHARS) or '(none)'}")
    return "\n".join(lines)


def full(turn: Turn) -> str:
    """A turn with its request, every tool call (results up to RESULT_CHARS)
    and the whole answer."""
    parts = [f"=== {_heading(turn)} ==="]
    if turn.script:
        parts.append(f"Script output:\n{turn.answer}")
        return "\n".join(parts)
    parts.append(f"User:\n{turn.prompt}")
    for number, use in enumerate(turn.tools, 1):
        args = json.dumps(use.args, ensure_ascii=False, default=str)
        result = use.result
        if len(result) > RESULT_CHARS:
            result = result[:RESULT_CHARS] + f"\n… [{len(use.result) - RESULT_CHARS:,} more characters]"
        parts.append(f"Tool call {number}: {use.name}({args})\nResult:\n{result}")
    parts.append(f"Answer:\n{turn.answer or '(none)'}")
    return "\n\n".join(parts)


# --- searching -------------------------------------------------------------------------

_WORD = re.compile(r"\w{2,}")


def search(turns: list[Turn], query: str) -> list[tuple[Turn, str]]:
    """Turns containing the query's words (in the request, the answer or a
    tool call), best first: most words found, then the newest. Each with a
    snippet around the first hit."""
    words = [w.lower() for w in _WORD.findall(query)]
    if not words:
        return []
    hits = []
    for turn in turns:
        text = _searchable(turn)
        lower = text.lower()
        found = [w for w in words if w in lower]
        if found:
            hits.append((len(set(found)), sum(lower.count(w) for w in found), turn, _snippet(text, lower, found[0])))
    hits.sort(key=lambda h: (h[0], h[2].index), reverse=True)
    return [(turn, snippet) for _, _, turn, snippet in hits]


def _searchable(turn: Turn) -> str:
    parts = [turn.prompt, turn.answer]
    for use in turn.tools:
        parts += [use.name, json.dumps(use.args, ensure_ascii=False, default=str), use.result]
    return "\n".join(parts)


def _snippet(text: str, lower: str, word: str) -> str:
    position = lower.find(word)
    start, end = max(0, position - SNIPPET_CHARS), position + len(word) + SNIPPET_CHARS
    snippet = " ".join(text[start:end].split())
    return ("…" if start else "") + snippet + ("…" if end < len(text) else "")


# --- dates --------------------------------------------------------------------------------


def parse_when(value: str | None, end: bool = False) -> datetime | None:
    """'today', 'yesterday', '2026-09-24' or '2026-09-24 14:00' (local time).
    For `end`, a date means the end of that day."""
    if not value or not str(value).strip():
        return None
    text = str(value).strip().lower()
    today = date.today()
    if text in ("today", "yesterday"):
        day = today if text == "today" else today - timedelta(days=1)
        moment = datetime.combine(day, time())
        return (moment + timedelta(days=1) if end else moment).astimezone()
    try:
        moment = datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        raise ValueError(f"'{value}' is not a date: use 'today', 'yesterday', '2026-09-24' or '2026-09-24 14:00'.") from None
    if end and len(text) <= 10:  # a date without a time: the whole day
        moment += timedelta(days=1)
    return moment if moment.tzinfo else moment.astimezone()


# --- the model's context -----------------------------------------------------------------


def window(messages: list[dict[str, Any]], turns: int) -> list[dict[str, Any]]:
    """The earlier turns the model gets: from a start that moves `turns`
    turns at once, so between `turns` and 2 × `turns` - 1 of them (the
    last `turns` while there are no more). The start stays put for
    `turns` prompts, and with it what Ollama has cached."""
    turn_ids = list(dict.fromkeys(m.get("turn_id") for m in messages))
    total = len(turn_ids)
    if turns <= 0 or total <= turns:
        return messages
    start = (total - turns) // turns * turns
    kept = set(turn_ids[start:])
    return [m for m in messages if m.get("turn_id") in kept]


def fit_history(messages: list[dict[str, Any]], num_ctx: int | None, share: float,
                settled: int | None = None) -> list[dict[str, Any]]:
    """History messages (as get_ui_session_history returns them) as the model
    gets them: whole while they fit in `share` of the context; beyond that
    the tool results of older turns become outlines, oldest turn first and
    never the newest, until they fit. Shortening only when needed: a list
    cut short looked complete to the model (Trico named two of fourteen
    flows), and the full result costs nothing while there is room.
    Skills loaded in older turns are left out (unloaded): the agent loads
    the one it needs now, and a long chat does not carry every skill it
    used.

    `settled`: the first so many turns are the window's settled block (see
    `window`). Only they lose their skills and, beyond half the budget,
    their long results, so the turns after them stay as they were until
    the window moves; the rest is shortened only when the whole history
    would not fit otherwise. Without it every turn but the newest counts
    as settled, and the history is shortened to the budget itself."""
    turn_ids = list(dict.fromkeys(m.get("turn_id") for m in messages))
    newest = turn_ids[-1:] or [None]
    settled_ids = turn_ids[:settled] if settled is not None else turn_ids
    block = [t for t in settled_ids if t not in newest]
    older = set(block)
    result = [_without_skills(m) if m.get("turn_id") in older else m for m in messages]
    budget = (num_ctx or UNSET_CONTEXT) * share * CHARS_PER_TOKEN
    if settled is not None:
        # The settled block to half the budget: room for the turns until the
        # window moves, which then stay whole. Measured with the newest turn
        # when it belongs to the block (right after a step) and without
        # skills, so the block is shortened the same way on every prompt
        # until the next step; the newest turn itself stays whole.
        def block_size() -> int:
            return _size([_without_skills(m) for m in result if m.get("turn_id") in settled_ids])

        for turn_id in block:
            if block_size() <= budget / 2:
                break
            result = [_outlined(m) if m.get("turn_id") == turn_id else m for m in result]
        if _size(result) > budget:
            # Still too large: every turn but the newest at once, not one
            # more each prompt (each would make Ollama read on from there)
            result = [m if m.get("turn_id") in newest else _outlined(m) for m in result]
        return _last_resort(result, budget)
    for turn_id in turn_ids[:-1]:
        if _size(result) <= budget:
            break
        result = [_outlined(m) if m.get("turn_id") == turn_id else m for m in result]
    return _last_resort(result, budget)


def _last_resort(messages: list[dict[str, Any]], budget: float) -> list[dict[str, Any]]:
    """When the outlined older turns still do not fit, the newest is outlined
    too, then the oldest turns go, until it fits: a history over the
    context made every later prompt overflow as well, and the model stopped
    without an answer each time."""
    if _size(messages) <= budget:
        return messages
    result = [_outlined(m) for m in messages]
    turn_ids = list(dict.fromkeys(m.get("turn_id") for m in result))
    for turn_id in turn_ids[:-1]:
        if _size(result) <= budget:
            break
        result = [m for m in result if m.get("turn_id") != turn_id]
    return result


def history_report(messages: list[dict[str, Any]], total_turns: int) -> dict[str, Any]:
    """What fit_history did, for the turn's telemetry: shortening the
    history happens unseen otherwise. `messages` as fit_history returned
    them; `total_turns` the session's earlier turns."""
    turns: dict[Any, dict[str, bool]] = {}
    for message in messages:
        seen = turns.setdefault(message.get("turn_index") or message.get("turn_id"), {"outlined": False, "skills": False})
        for step in message.get("steps") or []:
            result = str(step.get("result") or "")
            seen["outlined"] |= "[shortened from " in result
            seen["skills"] |= result == SKILL_LEFT_OUT
    return {
        "turns": len(turns),
        "outlined": [turn for turn, seen in turns.items() if seen["outlined"]],
        "skills_left_out": sum(1 for seen in turns.values() if seen["skills"]),
        "not_sent": max(0, total_turns - len(turns)),
    }


def _size(messages: list[dict[str, Any]]) -> int:
    """Characters the model gets: answers, thinking, tool results and the
    tool calls' arguments (a file written with write_text_file is all in
    its call: three drafts of a guide, 80,000 characters, went unseen and
    filled a 32k context on every prompt, 2026-12-04)."""
    total = 0
    for message in messages:
        total += len(str(message.get("content") or ""))
        for step in message.get("steps") or []:
            total += len(str(step.get("content") or "")) + len(str(step.get("result") or ""))
            if step.get("args"):
                total += len(json.dumps(step["args"], ensure_ascii=False, default=str))
    return total


def _short_args(value: Any, where: str) -> Any:
    """Long texts in a tool call's arguments left out (the file it wrote is
    in the work folder, the call itself in the session history)."""
    if isinstance(value, str) and len(value) > OUTLINE_CHARS:
        return f"[{len(value):,} characters, left out here; {where} shows them]"
    if isinstance(value, dict):
        return {key: _short_args(item, where) for key, item in value.items()}
    if isinstance(value, list):
        return [_short_args(item, where) for item in value]
    return value


def _without_skills(message: dict[str, Any]) -> dict[str, Any]:
    if not message.get("steps"):
        return message
    return {**message, "steps": [
        {**step, "result": SKILL_LEFT_OUT} if step.get("type") == "tool" and step.get("name") in SKILL_TOOLS
        else step for step in message["steps"]]}


def _outlined(message: dict[str, Any]) -> dict[str, Any]:
    if not message.get("steps"):
        return message
    where = f"session_history_read(turn={message['turn_index']})" if message.get("turn_index") else "session_history_read"
    steps = []
    for step in message["steps"]:
        if step.get("type") == "tool" and step.get("args"):
            step = {**step, "args": _short_args(step["args"], where)}
        text = str(step.get("result", ""))
        if step.get("type") == "tool" and step.get("result") != SKILL_LEFT_OUT and len(text) > OUTLINE_CHARS:
            again = f"; for the current state call {step['name']} again" if step.get("name") in STATE_TOOLS else ""
            step = {**step, "result": outline(text) + f"\n… [shortened from {len(text):,} characters: an outline "
                                                      f"only, the rest is not shown here; {where} shows it all{again}]"}
        steps.append(step)
    return {**message, "steps": steps}


def outline(text: str, limit: int = OUTLINE_CHARS) -> str:
    """What a long tool result keeps: its first line, its headings and the
    first line of each list item (a tool's head line, e.g. list_flows'
    "Flows (14): …", survives whole), or for JSON its keys and sizes, up to
    `limit` characters. The frame of outside content stays around it."""
    framed = _FRAME.match(text)
    if framed:
        return framed.group(1) + outline(framed.group(2), limit) + framed.group(3)
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    lines = _json_outline(data) if isinstance(data, (dict, list)) else _text_outline(text)
    kept, size = [], 0
    for line in lines:
        if size + len(line) > limit and kept:
            break
        kept.append(line)
        size += len(line) + 1
    return "\n".join(kept)


def _text_outline(text: str) -> list[str]:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    first, *rest = lines
    kept = [first[:OUTLINE_CHARS]]
    for line in rest:
        stripped = line.strip()
        if stripped.startswith("#") or _LIST_LINE.match(stripped):
            kept.append(line[:OUTLINE_LINE_CHARS] + ("…" if len(line) > OUTLINE_LINE_CHARS else ""))
    return kept


def _json_outline(data: Any) -> list[str]:
    def brief(value: Any) -> str:
        if isinstance(value, list):
            inner = f" of {{{', '.join(list(value[0])[:8])}}}" if value and isinstance(value[0], dict) else ""
            return f"[{len(value)} items{inner}]"
        if isinstance(value, dict):
            return "{" + ", ".join(list(value)[:8]) + (", …" if len(value) > 8 else "") + "}"
        text = json.dumps(value, ensure_ascii=False)
        return text if len(text) <= 80 else text[:80] + "…"

    if isinstance(data, list):
        return [f"{brief(data)}"] + [f"- {brief(item)}" for item in data[:5]]
    return [f"{key}: {brief(value)}" for key, value in data.items()]


def older_turns_note(total: int, shown: int) -> str | None:
    """For the model: how many turns it does not see, and how to find them."""
    hidden = total - shown
    if hidden <= 0:
        return None
    return (
        f"[Session: {hidden} earlier turn{'s' if hidden != 1 else ''} not shown here "
        f"(you see the last {shown}). session_history_search finds them by words, turn numbers or date.]"
    )
