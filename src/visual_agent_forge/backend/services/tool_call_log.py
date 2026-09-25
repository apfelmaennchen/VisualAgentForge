"""
Visual Agent Forge - Tool call log
==================================
Writes the append-only `tool_calls` table (models/audit.py): the job worker
puts a logger into the tool context, the ToolExecutor calls it after every
tool call. Each entry is written in its own session and transaction, so it
is stored even if the turn fails right after the call.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.models.audit import ToolCallLog

# Results can be whole documents; the log keeps their beginning
RESULT_CHARS = 4000


def make_tool_logger(db_path: str | Path | None, ids: dict[str, Any]) -> Callable[[dict[str, Any]], None] | None:
    """A logger for the ToolExecutor that stores each call with the job's
    ids (session, job, agent, flow run)."""
    if not db_path:
        return None

    def log(entry: dict[str, Any]) -> None:
        from visual_agent_forge.backend.core.database import get_session_by_path

        try:
            with get_session_by_path(db_path) as db:
                write_tool_call(db, {**ids, **entry})
        except Exception as err:
            # The log must never break the agent's turn
            logger.error(f"Could not log the call of tool '{entry.get('tool')}': {err}")

    return log


def write_tool_call(db: Session, entry: dict[str, Any]) -> None:
    result = entry.get("result")
    if result is not None:
        result = str(result)
        if len(result) > RESULT_CHARS:
            result = result[:RESULT_CHARS] + f"… [{len(result) - RESULT_CHARS} more characters]"
    db.add(ToolCallLog(
        started_at=entry["started_at"],
        duration=entry.get("duration") or 0.0,
        session_id=entry.get("session_id"),
        job_id=entry.get("job_id"),
        agent_id=entry.get("agent_id"),
        flow_exec_id=entry.get("flow_exec_id"),
        tool=entry["tool"],
        args_json=json.dumps(entry.get("args") or {}, ensure_ascii=False, default=str),
        approval=entry.get("approval"),
        executed=bool(entry.get("executed")),
        is_error=bool(entry.get("is_error")),
        result=result,
    ))
    db.commit()


def tool_calls(db: Session, session_id: str | None = None, job_id: str | None = None,
               limit: int = 200) -> list[ToolCallLog]:
    """The newest calls first, optionally of one session (and its
    sub-sessions) or one job."""
    stmt = select(ToolCallLog).order_by(ToolCallLog.id.desc()).limit(limit)
    if session_id:
        stmt = stmt.where(ToolCallLog.session_id.like(f"{session_id}%"))
    if job_id:
        stmt = stmt.where(ToolCallLog.job_id == job_id)
    return list(db.scalars(stmt).all())
