"""
Visual Agent Forge - Session History
====================================
The earlier turns of a session, for the agent itself: the model gets only
the last VAF_HISTORY_TURNS turns (and of those only the newest with its full
tool results); older turns stay in the database and are found with the
session_history tools: by words, turn numbers or dates, each turn
compressed to a few lines, or read in full.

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

from visual_agent_forge.backend.models.chat import SessionMessage, SessionTurn

PROMPT_CHARS = 200  # of a compressed turn
ANSWER_CHARS = 300
RESULT_CHARS = 2_000  # per tool result of a turn read in full
OLDER_RESULT_CHARS = 500  # tool results of older turns in the model's context
SNIPPET_CHARS = 80  # on each side of a search hit

# Skill instructions: a cut-off procedure misleads more than none (the
# model sees it "has" the skill and follows half of it)
SKILL_TOOLS = ("load_skill_profile", "load_skill_resource")
SKILL_LEFT_OUT = "[Skill instructions of an earlier turn, left out here: load the skill again when you need it.]"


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


def shorten_older_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """History messages (as get_ui_session_history returns them) with the tool
    results of all but the newest turn shortened: a spreadsheet or PDF read
    three turns ago would otherwise fill the context again on every turn.
    Skills loaded then are left out whole (unloaded): the agent loads the
    one it needs now, and a long chat does not carry every skill it used."""
    turn_ids = [m.get("turn_id") for m in messages]
    newest = turn_ids[-1] if turn_ids else None
    result = []
    for message in messages:
        if message.get("turn_id") == newest or not message.get("steps"):
            result.append(message)
            continue
        steps = []
        for step in message["steps"]:
            text = str(step.get("result", ""))
            if step.get("type") == "tool" and step.get("name") in SKILL_TOOLS:
                step = {**step, "result": SKILL_LEFT_OUT}
            elif step.get("type") == "tool" and len(text) > OLDER_RESULT_CHARS:
                where = f"session_history_read(turn={message['turn_index']})" if message.get("turn_index") else "session_history_read"
                step = {**step, "result": text[:OLDER_RESULT_CHARS] + f"… [shortened; {where} shows it all]"}
            steps.append(step)
        result.append({**message, "steps": steps})
    return result


def older_turns_note(total: int, shown: int) -> str | None:
    """For the model: how many turns it does not see, and how to find them."""
    hidden = total - shown
    if hidden <= 0:
        return None
    return (
        f"[Session: {hidden} earlier turn{'s' if hidden != 1 else ''} not shown here "
        f"(you see the last {shown}). session_history_search finds them by words, turn numbers or date.]"
    )
