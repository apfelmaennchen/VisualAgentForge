"""
Database services for managing chat sessions, turn execution history,
session memories, and telemetry metrics persistence.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from visual_agent_forge.backend.models.chat import Base, SessionMessage, SessionTurn
from visual_agent_forge.backend.models.memory import SessionMemoryModel
from visual_agent_forge.backend.schemas.telemetry import TurnTelemetry


def get_next_turn_index(db: Session, session_id: str) -> int:
    """Calculates the next sequential turn_index for a given session."""
    stmt = select(func.max(SessionTurn.turn_index)).where(SessionTurn.session_id == session_id)
    max_turn = db.scalar(stmt)
    return (max_turn or 0) + 1


def _fetch_recent_messages_with_telemetry(
    db: Session,
    session_id: str,
    max_turns: Optional[int]
) -> List[Tuple[SessionMessage, Optional[str]]]:
    """
    Helper: Fetches messages for the last N turns in chronological order,
    joining SessionTurn to include turn-level telemetry_json.
    """
    turn_stmt = select(SessionTurn.id).where(SessionTurn.session_id == session_id)

    if max_turns is not None:
        turn_stmt = turn_stmt.order_by(SessionTurn.turn_index.desc()).limit(max_turns)
    else:
        turn_stmt = turn_stmt.order_by(SessionTurn.turn_index.asc())

    recent_turn_ids = db.scalars(turn_stmt).all()
    if not recent_turn_ids:
        return []

    msg_stmt = (
        select(SessionMessage, SessionTurn.telemetry_json)
        .join(SessionTurn, SessionMessage.turn_id == SessionTurn.id)
        .where(SessionMessage.turn_id.in_(recent_turn_ids))
        .order_by(SessionTurn.turn_index.asc(), SessionMessage.step_index.asc())
    )
    return list(db.execute(msg_stmt).all())


def load_formatted_history(
    db: Session,
    session_id: str,
    max_turns: int = 10
) -> List[Dict[str, str]]:
    """Exclusively for the LLM worker: Lightweight role/content format."""
    records = _fetch_recent_messages_with_telemetry(db, session_id, max_turns)
    formatted = []

    for msg, _ in records:
        if msg.role == "user" and msg.content:
            formatted.append({"role": "user", "content": msg.content})

        elif msg.role == "assistant":
            text_content = msg.content
            if not text_content and msg.steps_json:
                try:
                    steps = json.loads(msg.steps_json)
                    for step in reversed(steps):
                        if step.get("type") in ("content", "message", "response", "text") and step.get("content"):
                            text_content = step.get("content")
                            break
                        elif isinstance(step, dict) and "output" in step:
                            text_content = str(step["output"])
                            break
                except Exception:
                    pass

            if text_content:
                formatted.append({"role": "assistant", "content": text_content})

    return formatted


def get_ui_session_history(
    db: Session,
    session_id: str,
    max_turns: Optional[int] = 10
) -> List[Dict[str, Any]]:
    """Fetches session messages with their associated turn telemetry for UI rendering."""
    messages = (
        db.query(SessionMessage)
        .options(joinedload(SessionMessage.turn))
        .filter(SessionMessage.turn.has(session_id=session_id))
        .order_by(SessionMessage.id.asc())
        .all()
    )

    if max_turns:
        messages = messages[-(max_turns * 2):]

    ui_history = []

    for msg in messages:
        steps_data = []
        if msg.steps_json:
            try:
                steps_data = json.loads(msg.steps_json)
            except Exception:
                steps_data = []

        telemetry_data = None
        if msg.role == "assistant" and msg.turn and msg.turn.telemetry_json:
            try:
                raw_telemetry = json.loads(msg.turn.telemetry_json)
                if isinstance(raw_telemetry, dict) and "metrics" in raw_telemetry:
                    telemetry_data = raw_telemetry["metrics"]
                else:
                    telemetry_data = raw_telemetry
            except Exception:
                telemetry_data = None

        ui_history.append({
            "id": str(msg.id),
            "turn_id": str(msg.turn_id),
            "step_index": msg.step_index,
            "role": msg.role,
            "content": msg.content or "",
            "steps": steps_data,
            "telemetry": telemetry_data,
        })

    return ui_history


def save_user_prompt_turn(
    db: Session,
    session_id: str,
    turn_index: int,
    prompt: str,
) -> str:
    """
    Persists the user prompt turn immediately when a job starts.
    Guarantees the session ID and prompt exist in DB queries instantly.
    Returns the generated turn.id string.
    """
    turn = SessionTurn(
        session_id=session_id,
        turn_index=turn_index,
        telemetry_json=None,
    )
    db.add(turn)
    db.flush()

    user_msg = SessionMessage(
        turn_id=turn.id,
        step_index=0,
        role="user",
        content=prompt,
    )
    db.add(user_msg)
    db.commit()

    return str(turn.id)


def complete_turn_history(
    db: Session,
    turn_id: str,
    final_steps: List[Dict[str, Any]],
    telemetry: Optional[TurnTelemetry] = None,
) -> None:
    """
    Appends the assistant execution message and updates telemetry upon stream completion.
    """
    turn = db.query(SessionTurn).filter(SessionTurn.id == turn_id).first()
    if not turn:
        return

    if telemetry:
        turn.telemetry_json = (
            telemetry.model_dump_json() if hasattr(telemetry, "model_dump_json") else json.dumps(telemetry)
        )

    assistant_text = ""
    for step in reversed(final_steps):
        if step.get("type") in ("content", "message", "response", "text") and step.get("content"):
            assistant_text = step.get("content")
            break

    assistant_msg = SessionMessage(
        turn_id=turn.id,
        step_index=1,
        role="assistant",
        content=assistant_text,
        steps_json=json.dumps(final_steps, ensure_ascii=False),
    )
    db.add(assistant_msg)
    db.commit()


def save_turn_history(
    db: Session,
    session_id: str,
    turn_index: int,
    prompt: str,
    final_steps: List[Dict[str, Any]],
    telemetry: Optional[TurnTelemetry] = None,
) -> None:
    """Atomic convenience wrapper for full turn persistence."""
    turn_id = save_user_prompt_turn(db, session_id, turn_index, prompt)
    complete_turn_history(db, turn_id, final_steps, telemetry)


def clear_session_history(db: Session, session_id: str) -> int:
    """
    Deletes all turns, messages, and key-value memories for a session.
    Returns deleted turn count.
    """
    turn_ids = db.scalars(
        select(SessionTurn.id).where(SessionTurn.session_id == session_id)
    ).all()

    db.execute(
        delete(SessionMemoryModel).where(SessionMemoryModel.session_id == session_id)
    )

    if not turn_ids:
        db.commit()
        return 0

    deleted_count = len(turn_ids)

    db.execute(
        delete(SessionMessage).where(SessionMessage.turn_id.in_(turn_ids))
    )

    db.execute(
        delete(SessionTurn).where(SessionTurn.session_id == session_id)
    )

    db.commit()

    return deleted_count


def get_all_session_ids(db: Session) -> List[str]:
    """
    Retrieves a list of all unique session IDs present in the database,
    ordered by session_id.
    """
    stmt = (
        select(SessionTurn.session_id)
        .distinct()
        .order_by(SessionTurn.session_id)
    )
    return list(db.scalars(stmt).all())

def save_script_turn(
    db: Session,
    session_id: str,
    turn_index: int,
    script_name: str,
    output: str,
    steps_data: Optional[List[Dict[str, Any]]] = None,
    telemetry: Optional[TurnTelemetry] = None,
) -> str:
    """
    Persists a standalone script execution turn into session history using role="script".
    """
    turn = SessionTurn(
        session_id=session_id,
        turn_index=turn_index,
        telemetry_json=(
            telemetry.model_dump_json() if hasattr(telemetry, "model_dump_json") else json.dumps(telemetry)
        ) if telemetry else None,
    )
    db.add(turn)
    db.flush()

    script_msg = SessionMessage(
        turn_id=turn.id,
        step_index=0,
        role="script",
        content=f"[{script_name}] {output}",
        steps_json=json.dumps(steps_data or [], ensure_ascii=False),
    )
    db.add(script_msg)
    db.commit()

    return str(turn.id)