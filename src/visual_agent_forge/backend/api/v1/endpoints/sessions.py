from urllib.parse import unquote

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.schemas.chat import UISessionHistoryResponse
from visual_agent_forge.backend.schemas.sessions import SessionListResponse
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
    decoded_session_id = unquote(session_id)
    history = get_ui_session_history(
        db=db,
        session_id=decoded_session_id,
        max_turns=max_turns,
        job_id=job_id,
        flow_id=flow_id,
        flow_execution_id=flow_execution_id,
    )

    return UISessionHistoryResponse(
        session_id=decoded_session_id,
        messages=history or [],
    )


@router.delete(
    "/{session_id:path}/history",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear Session History",
    description="Deletes all turns and messages for the specified session ID.",
)
def delete_session_history_endpoint(
    session_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
):
    decoded_session_id = unquote(session_id)
    workbench_root = project.workbench_dir
    clear_session_history(
        db=db, session_id=decoded_session_id, workbench_root=workbench_root
    )


# -----------------------------------------------------------------------------
# 3. Session Jobs Endpoint
# -----------------------------------------------------------------------------
@router.get(
    "/{session_id:path}/jobs",
    summary="Get all jobs for a specific session",
)
async def get_session_jobs(
    session_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
    status: str | None = Query(
        default=None,
        description="Filter jobs by status (e.g. 'started', 'completed', 'error')",
    ),
):
    """Fetches all agent execution jobs associated with a given session handle."""
    decoded_session_id = unquote(session_id)
    query = db.query(AgentJob).filter(AgentJob.session_id == decoded_session_id)

    if status:
        query = query.filter(AgentJob.status == status)

    jobs = query.order_by(AgentJob.created_at.asc()).all()

    return {
        "session_id": decoded_session_id,
        "total": len(jobs),
        "jobs": [
            {
                "id": job.id,
                "agent_id": job.agent_id,
                "status": job.status,
                "result": job.result,
                "error_message": job.error_message,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "updated_at": job.updated_at.isoformat() if job.updated_at else None,
            }
            for job in jobs
        ],
    }