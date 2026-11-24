"""Database services for managing chat sessions, turn execution history,

session memories, and telemetry metrics persistence.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload

from visual_agent_forge.schemas.jobs import JOB_STARTED
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.models import AgentJob, SessionArchive, SessionMemoryModel, SessionMessage, SessionTurn
from visual_agent_forge.backend.schemas.telemetry import TurnTelemetry


def get_next_turn_index(db: Session, session_id: str) -> int:
    """Calculates the next sequential turn_index for a given session."""
    stmt = select(func.max(SessionTurn.turn_index)).where(
        SessionTurn.session_id == session_id
    )
    max_turn = db.scalar(stmt)
    return (max_turn or 0) + 1


def _fetch_recent_messages_with_telemetry(
    db: Session, session_id: str, max_turns: int | None
) -> list[tuple[SessionMessage, str | None]]:
    """Helper: Fetches messages for the last N turns in chronological order,

    joining SessionTurn to include turn-level telemetry_json.
    """
    turn_stmt = select(SessionTurn.id).where(
        SessionTurn.session_id == session_id
    )

    if max_turns is not None:
        turn_stmt = turn_stmt.order_by(SessionTurn.turn_index.desc()).limit(
            max_turns
        )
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


def get_ui_session_history(
    db: Session,
    session_id: str,
    max_turns: int | None = 10,
    job_id: str | None = None,
    flow_id: str | None = None,
    flow_execution_id: str | None = None,
) -> list[dict[str, Any]]:
    """Fetches session messages with their associated turn telemetry for UI rendering.

    Supports optional filtering by job_id, flow_id, or flow_execution_id.
    """
    messages = (
        db.query(SessionMessage)
        .options(joinedload(SessionMessage.turn))
        .filter(SessionMessage.turn.has(session_id=session_id))
        .order_by(SessionMessage.id.asc())
        .all()
    )

    if max_turns:
        messages = messages[-(max_turns * 2) :]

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
                if (
                    isinstance(raw_telemetry, dict)
                    and "metrics" in raw_telemetry
                ):
                    telemetry_data = raw_telemetry["metrics"]
                else:
                    telemetry_data = raw_telemetry
            except Exception:
                telemetry_data = None

        ui_history.append(
            {
                "id": str(msg.id),
                "turn_id": str(msg.turn_id),
                "turn_index": msg.turn.turn_index if msg.turn else None,
                "step_index": msg.step_index,
                "role": msg.role,
                "content": msg.content or "",
                "steps": steps_data,
                "telemetry": telemetry_data,
                "status": msg.status or "completed",
            }
        )

    # Post-filtering based on telemetry metadata attributes
    if job_id:
        ui_history = [
            m for m in ui_history
            if m.get("telemetry") and m["telemetry"].get("job_id") == job_id
        ]

    if flow_id:
        ui_history = [
            m for m in ui_history
            if m.get("telemetry") and m["telemetry"].get("flow_id") == flow_id
        ]

    if flow_execution_id:
        ui_history = [
            m for m in ui_history
            if m.get("telemetry")
            and m["telemetry"].get("flow_exec_id") == flow_execution_id
        ]

    return ui_history


def save_user_prompt_turn(
    db: Session,
    session_id: str,
    turn_index: int,
    prompt: str,
) -> str:
    """Persists the user prompt turn immediately when a job starts.

    Guarantees the session ID and prompt exist in DB queries instantly. Returns
    the generated turn.id string.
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


def _telemetry_json(telemetry: TurnTelemetry | dict[str, Any] | str | None) -> str | None:
    if hasattr(telemetry, "model_dump_json"):
        return telemetry.model_dump_json(exclude_none=True, fallback=str)
    if isinstance(telemetry, dict):
        return json.dumps(telemetry, default=str)
    if isinstance(telemetry, str):
        return telemetry
    return None


def _answer_text(steps: list[dict[str, Any]]) -> str:
    for step in reversed(steps):
        if step.get("type") in ("content", "message", "response", "text") and step.get("content"):
            return step.get("content")
    return ""


def start_assistant_message(
    db: Session, turn_id: str | int, telemetry: dict[str, Any] | None = None
) -> int:
    """Creates the turn's assistant message with status `running` when the
    job starts, so its steps can be saved while they happen. `telemetry` is
    the turn's tracing ids (job, agent, flow run) until the full telemetry
    arrives at the end; with them a cancelled turn is still found by job."""
    if telemetry:
        turn = db.query(SessionTurn).filter(SessionTurn.id == turn_id).first()
        if turn:
            turn.telemetry_json = _telemetry_json(telemetry)
    msg = SessionMessage(
        turn_id=int(turn_id), step_index=1, role="assistant", content="", steps_json="[]", status="running"
    )
    db.add(msg)
    db.commit()
    return msg.id


def save_partial_steps(db: Session, message_id: int, steps: list[dict[str, Any]]) -> None:
    """Saves the steps of a running turn (after each tool call, approval or
    thinking block): what already happened stays recorded if the turn is
    cancelled or the process dies."""
    db.execute(
        update(SessionMessage)
        .where(SessionMessage.id == message_id)
        .values(steps_json=json.dumps(steps, ensure_ascii=False, default=str))
    )
    db.commit()


def turn_notice(status: str, steps: list[dict[str, Any]], error: str | None = None) -> str:
    """The closing line of a turn that did not finish, for the reader and for
    the model in the next turn: which tool calls had been made (their effects
    are not undone)."""
    reason = {
        "cancelled": "Stopped by the user",
        "error": f"Stopped by an error ({error})" if error else "Stopped by an error",
        "interrupted": "Interrupted: Visual Agent Forge was stopped while this turn ran",
    }.get(status, f"Ended ({status})")
    calls = sum(1 for step in steps if step.get("type") == "tool")
    if calls:
        done = f"{calls} tool call{'s' if calls != 1 else ''} had been made; what they did is not undone."
    else:
        done = "No tool had been called."
    return f"{reason} before the turn was finished. {done}"


def close_partial_turn(
    db: Session,
    message_id: int,
    steps: list[dict[str, Any]],
    status: str,
    error: str | None = None,
) -> list[dict[str, Any]]:
    """Closes a turn that did not finish (cancelled, error, interrupted): its
    steps so far plus a notice step. Returns the saved steps."""
    # An earlier end-of-turn notice is replaced; a tool-limit notice stays
    closed = [s for s in steps if s.get("type") != "notice" or s.get("status") == "limit"]
    closed.append({"type": "notice", "status": status, "content": turn_notice(status, closed, error)})
    db.execute(
        update(SessionMessage)
        .where(SessionMessage.id == message_id)
        .values(
            steps_json=json.dumps(closed, ensure_ascii=False, default=str),
            content=_answer_text(closed),
            status=status,
        )
    )
    db.commit()
    return closed


def interrupt_running_messages(db: Session, keep_job_ids: set[str] | frozenset[str] = frozenset()) -> int:
    """Turns still `running` whose process ended (crash, restart) are closed
    as `interrupted`; those of the jobs in `keep_job_ids` (still running in
    another process, e.g. the `vaf` CLI) are left alone."""
    running = [
        msg for msg in db.query(SessionMessage).filter(SessionMessage.status == "running").all()
        if (msg.turn.telemetry or {}).get("job_id") not in keep_job_ids
    ]
    for msg in running:
        try:
            steps = json.loads(msg.steps_json or "[]")
        except json.JSONDecodeError:
            steps = []
        close_partial_turn(db, msg.id, steps, "interrupted")
    return len(running)


def model_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The session history as the model gets it: without turns still running
    (another job), and with the notice of an unfinished turn as text, so the
    model knows which of its tool calls already ran."""
    history = []
    for msg in messages:
        if msg.get("status") == "running":
            continue
        steps = msg.get("steps") or []
        if any(step.get("type") == "notice" for step in steps):
            msg = {**msg, "steps": [
                {"type": "content", "content": f"[{step.get('content')}]"} if step.get("type") == "notice" else step
                for step in steps
            ]}
        history.append(msg)
    return history


def complete_turn_history(
    db: Session,
    turn_id: str,
    final_steps: list[dict[str, Any]],
    telemetry: TurnTelemetry | dict[str, Any] | None = None,
    message_id: int | None = None,
) -> None:
    """Stores the finished turn: its telemetry and the assistant message
    (the running message `message_id` if the steps were saved during the
    turn, else a new one)."""
    turn = db.query(SessionTurn).filter(SessionTurn.id == turn_id).first()
    if not turn:
        return

    if telemetry is not None:
        turn.telemetry_json = _telemetry_json(telemetry)

    assistant_text = _answer_text(final_steps)
    steps_json = json.dumps(final_steps, ensure_ascii=False, default=str)
    assistant_msg = db.get(SessionMessage, message_id) if message_id is not None else None
    if assistant_msg is None:
        assistant_msg = SessionMessage(turn_id=turn.id, step_index=1, role="assistant")
        db.add(assistant_msg)
    assistant_msg.content = assistant_text
    assistant_msg.steps_json = steps_json
    assistant_msg.status = "completed"
    db.commit()


def save_turn_history(
    db: Session,
    session_id: str,
    turn_index: int,
    prompt: str,
    final_steps: list[dict[str, Any]],
    telemetry: TurnTelemetry | dict[str, Any] | None = None,
) -> None:
    """Atomic convenience wrapper for full turn persistence."""
    turn_id = save_user_prompt_turn(db, session_id, turn_index, prompt)
    complete_turn_history(db, turn_id, final_steps, telemetry)




def clear_session_history(
    db: Session, session_id: str, workbench_root: Path | None = None
) -> list[str]:
    """Deletes the session: its turns, messages and session memories, those of
    its sub-sessions ('<session>/...') and its work folder, unless a job is
    running in it.

    Returns the files that could not be deleted (on Windows, a file open in
    another program is locked); the history is gone either way.
    Raises ValueError if a job is running in the session or a sub-session.
    """
    # The session and its sub-sessions: 's1' and 's1/sub_…', not 's10'
    prefix = session_id.rstrip("/") + "/"
    session_ids = sorted(
        {
            sid
            for sid in db.scalars(select(SessionTurn.session_id).distinct()).all()
            if sid == session_id or sid.startswith(prefix)
        }
        | {session_id}
    )

    active_jobs = db.scalars(
        select(AgentJob.id).where(
            AgentJob.session_id.in_(session_ids),
            AgentJob.status == JOB_STARTED,
        )
    ).all()
    if active_jobs:
        job_list = ", ".join(active_jobs)
        logger.warning(f"Session '{session_id}' not deleted: jobs running ({job_list}).")
        raise ValueError(
            f"Cannot clear session '{session_id}': Active jobs currently running ({job_list})."
        )

    turn_ids = db.scalars(
        select(SessionTurn.id).where(SessionTurn.session_id.in_(session_ids))
    ).all()
    db.execute(delete(SessionMemoryModel).where(SessionMemoryModel.session_id.in_(session_ids)))
    db.execute(delete(SessionArchive).where(SessionArchive.session_id.in_(session_ids)))
    if turn_ids:
        db.execute(delete(SessionMessage).where(SessionMessage.turn_id.in_(turn_ids)))
        db.execute(delete(SessionTurn).where(SessionTurn.session_id.in_(session_ids)))
    db.commit()
    logger.info(f"Session '{session_id}' deleted ({len(turn_ids)} turns, "
                f"{len(session_ids) - 1} sub-sessions).")

    return _delete_work_folder(Path(workbench_root), session_id) if workbench_root else []


def _delete_work_folder(workbench_root: Path, session_id: str) -> list[str]:
    """Deletes the session's folder (its sub-sessions' folders lie inside it).
    Files that cannot be deleted are skipped, not the rest: one open PDF must
    not keep all the others. Returns the skipped ones, relative to the
    workbench."""
    root = workbench_root.resolve()
    folder = (root / session_id).resolve()
    if folder == root or not folder.is_relative_to(root) or not folder.is_dir():
        return []
    kept: list[str] = []

    def skip(_function, path, _error) -> None:
        if Path(path) != folder:  # the folder itself stays when a file in it does
            kept.append(Path(path).relative_to(root).as_posix())

    shutil.rmtree(folder, onexc=skip)
    # A folder that stays because a file in it does is not worth naming
    kept = sorted(k for k in kept if not any(other.startswith(k + "/") for other in kept))
    if kept:
        logger.warning(f"Session '{session_id}': {len(kept)} file(s) in its work folder could not be deleted.")
    return kept


# A flow step's result in the session (a tool's, a decision's): long results
# are cut there; the run record and the step's card keep them whole
STEP_TURN_CHARS = 20_000


def record_step_turn(db_path: Any, session_id: str, kind: str, name: str, inputs: dict[str, Any],
                     output: str) -> None:
    """A flow step without an agent (tool, decision) as a turn of its session,
    like a script step: the Workbench shows it, the session_history tools
    find it."""
    if len(output) > STEP_TURN_CHARS:
        output = output[:STEP_TURN_CHARS] + f"\n… [{len(output) - STEP_TURN_CHARS:,} more characters in the run record]"
    from visual_agent_forge.backend.core.database import get_session_by_path  # the module imports this one

    db = get_session_by_path(db_path)
    try:
        save_script_turn(
            db=db, session_id=session_id, turn_index=get_next_turn_index(db, session_id),
            script_name=f"{kind} {name}", output=output,
            steps_data=[{"type": f"{kind}_execution", kind: name,
                         "inputs": json.loads(json.dumps(inputs, default=str))}],
        )
        db.commit()
    except Exception as err:
        db.rollback()
        logger.error(f"Could not save the {kind} step '{name}' in session '{session_id}': {err}")
    finally:
        db.close()


def save_script_turn(
    db: Session,
    session_id: str,
    turn_index: int,
    script_name: str,
    output: str,
    steps_data: list[dict[str, Any]] | None = None,
    telemetry: TurnTelemetry | dict[str, Any] | None = None,
) -> str:
    """Persists a standalone script execution turn into session history using

    role="script".
    """
    telemetry_json_str = None
    if telemetry is not None:
        if hasattr(telemetry, "model_dump_json"):
            telemetry_json_str = telemetry.model_dump_json(exclude_none=True, fallback=str)
        elif isinstance(telemetry, dict):
            telemetry_json_str = json.dumps(telemetry, default=str)
        elif isinstance(telemetry, str):
            telemetry_json_str = telemetry

    turn = SessionTurn(
        session_id=session_id,
        turn_index=turn_index,
        telemetry_json=telemetry_json_str,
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