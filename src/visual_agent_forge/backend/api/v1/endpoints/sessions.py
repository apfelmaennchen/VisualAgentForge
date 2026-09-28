"""Chat sessions of a project: their ids, a session's history, deleting it."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.schemas.sessions import (
    SessionClearedResponse,
    SessionListResponse,
    UISessionHistoryResponse,
)
from visual_agent_forge.backend.services.db_services import (
    clear_session_history,
    get_all_session_ids,
    get_ui_session_history,
)

router = APIRouter()


# -----------------------------------------------------------------------------
# 1. Root Sessions Endpoint (Must come before path parameters)
# -----------------------------------------------------------------------------
@router.get(
    "",
    response_model=SessionListResponse,
    summary="Get All Session IDs",
    description="Returns a list of all existing session IDs stored in the database.",
)
def get_sessions_endpoint(
    db: Session = Depends(get_db),
):
    sessions = get_all_session_ids(db=db)

    return SessionListResponse(
        sessions=sessions,
        count=len(sessions),
    )


# -----------------------------------------------------------------------------
# 2. Session History Endpoints
# -----------------------------------------------------------------------------
@router.get(
    "/{session_id:path}/history",
    response_model=UISessionHistoryResponse,
    response_model_exclude_none=False,
    summary="Get UI Chat History",
    description=(
        "Retrieves formatted chat messages, sequencer steps, and telemetry metrics. "
        "Supports filtering by job_id, flow_id, or flow_execution_id."
    ),
)
def get_session_history_endpoint(
    session_id: str,
    max_turns: int | None = Query(
        default=10,
        ge=1,
        description="Number of recent turns to retrieve. If omitted, all available turns will be loaded.",
    ),
    job_id: str | None = Query(
        default=None,
        description="Filter history messages belonging to a specific agent job ID.",
    ),
    flow_id: str | None = Query(
        default=None,
        description="Filter history messages belonging to a specific DAG flow blueprint ID.",
    ),
    flow_execution_id: str | None = Query(
        default=None,
        description="Filter history messages belonging to a specific DAG flow execution run.",
    ),
    db: Session = Depends(get_db),
):
    history = get_ui_session_history(
        db=db,
        session_id=session_id,
        max_turns=max_turns,
        job_id=job_id,
        flow_id=flow_id,
        flow_execution_id=flow_execution_id,
    )

    return UISessionHistoryResponse(
        session_id=session_id,
        messages=history or [],
    )


@router.delete(
    "/{session_id:path}/history",
    response_model=SessionClearedResponse,
    summary="Clear Session History",
    description=(
        "Deletes the session's turns, messages and work folder, with its sub-sessions. "
        "keep_files=true keeps the work folder (a fresh test run with the files attached "
        "for it). 409 while a job runs in it; files that could not be deleted are listed."
    ),
)
def delete_session_history_endpoint(
    session_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
    keep_files: bool = Query(False, description="Keep the work folder"),
) -> SessionClearedResponse:
    try:
        folder = None if keep_files else project.workbench_dir
        kept = clear_session_history(db=db, session_id=session_id, workbench_root=folder)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err
    return SessionClearedResponse(kept_files=kept)
