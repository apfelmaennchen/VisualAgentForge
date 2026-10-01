"""
Visual Agent Forge - Flow Run Repository
========================================
Synchronous persistence of FlowRunState in the project SQLite database.
Call from worker threads (asyncio.to_thread), never directly on the event loop.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunSummary


def save_run(db_path: str | Path, run: FlowRunState, state_json: str) -> None:
    """Upserts a run. `state_json` is serialized by the caller (on the event
    loop) so the state cannot change while it is being written."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(FlowRun, run.execution_id)
        if row is None:
            row = FlowRun(id=run.execution_id, created_at=run.created_at)
            db.add(row)
        row.flow_id = run.flow_id
        row.session_id = run.session_id
        row.status = run.status.value
        row.current_index = run.current_index
        row.total_steps = run.total_steps
        row.error = run.error
        row.state_json = state_json
        row.updated_at = run.updated_at
        row.pid = os.getpid()  # the process that saves a run drives it
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def delete_run(db_path: str | Path, execution_id: str) -> bool:
    """Removes a run from the run history (its session and jobs stay)."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(FlowRun, execution_id)
        if row is None:
            return False
        db.delete(row)
        db.commit()
        return True
    finally:
        db.close()


def load_run(db_path: str | Path, execution_id: str) -> FlowRunState | None:
    db = get_session_by_path(db_path)
    try:
        row = db.get(FlowRun, execution_id)
        return FlowRunState.model_validate_json(row.state_json) if row else None
    finally:
        db.close()


def list_runs(
    db_path: str | Path, flow_id: str | None = None, limit: int = 20
) -> list[FlowRunSummary]:
    db = get_session_by_path(db_path)
    try:
        query = db.query(FlowRun)
        if flow_id:
            query = query.filter(FlowRun.flow_id == flow_id)
        rows = query.order_by(FlowRun.created_at.desc()).limit(limit).all()
        return [
            FlowRunSummary(
                execution_id=row.id,
                flow_id=row.flow_id,
                session_id=row.session_id,
                status=row.status,
                current_index=row.current_index,
                total_steps=row.total_steps,
                error=row.error,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
    finally:
        db.close()


def run_pid(db_path: str | Path, execution_id: str) -> int | None:
    """The process that last drove the run."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(FlowRun, execution_id)
        return row.pid if row else None
    finally:
        db.close()


def ended_since(db_path: str | Path, since: datetime, flow_id: str | None, statuses: list[str],
                exclude_flow: str | None = None, limit: int = 50) -> list[FlowRunState]:
    """Runs that ended (one of `statuses`) at or after `since`, oldest
    first; `flow_id` None: of every flow but `exclude_flow`. For 'after'
    triggers: whichever process drove the run (server, `vaf`), it is here."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(FlowRun).filter(FlowRun.status.in_(statuses),
                                         FlowRun.updated_at >= since.astimezone(timezone.utc).replace(tzinfo=None))
        if flow_id is not None:
            query = query.filter(FlowRun.flow_id == flow_id)
        elif exclude_flow is not None:
            query = query.filter(FlowRun.flow_id != exclude_flow)
        rows = query.order_by(FlowRun.updated_at.asc(), FlowRun.id.asc()).limit(limit).all()
        return [FlowRunState.model_validate_json(row.state_json) for row in rows]
    finally:
        db.close()


def latest_ended(db_path: str | Path, flow_id: str | None, statuses: list[str],
                 exclude_flow: str | None = None) -> FlowRunState | None:
    """The newest run that ended so (for a test fire)."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(FlowRun).filter(FlowRun.status.in_(statuses))
        if flow_id is not None:
            query = query.filter(FlowRun.flow_id == flow_id)
        elif exclude_flow is not None:
            query = query.filter(FlowRun.flow_id != exclude_flow)
        row = query.order_by(FlowRun.updated_at.desc()).first()
        return FlowRunState.model_validate_json(row.state_json) if row else None
    finally:
        db.close()
