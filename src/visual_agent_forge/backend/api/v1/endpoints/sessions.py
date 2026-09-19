from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.schemas.chat import UISessionHistoryResponse
from visual_agent_forge.backend.schemas.sessions import SessionListResponse
from visual_agent_forge.backend.services.db_services import (
    get_ui_session_history,
    clear_session_history,
    get_all_session_ids,
)

router = APIRouter()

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

@router.get(
    "/{session_id}/history",
    response_model=UISessionHistoryResponse,
    response_model_exclude_none=False,  # <-- Garantiert, dass 'telemetry' nicht aus dem JSON gefiltert wird
    summary="Get UI Chat History",
    description="Retrieves formatted chat messages, sequencer steps, and telemetry metrics for the frontend_old.",
)
def get_session_history_endpoint(
    session_id: str,
    max_turns: Optional[int] = Query(
        default=10,
        ge=1,
        description="Number of recent turns to retrieve. If omitted, all available turns will be loaded.",
    ),
    db: Session = Depends(get_db),
):
    # Retrieve formatted session history including steps and telemetry from DB
    history = get_ui_session_history(db=db, session_id=session_id, max_turns=max_turns)

    # WICHTIG: Leere History ist valide (z. B. frische Session) -> Kein 404!
    return UISessionHistoryResponse(
        session_id=session_id,
        messages=history or [],
    )


@router.delete(
    "/{session_id}/history",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear Session History",
    description="Deletes all turns and messages for the specified session ID.",
)
def delete_session_history_endpoint(
    session_id: str,
    db: Session = Depends(get_db),
):
    clear_session_history(db=db, session_id=session_id)
    return None


@router.get("/{session_id}/jobs", summary="Get all jobs for a specific session")
async def get_session_jobs(
    session_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
    status: Optional[str] = Query(
        default=None,
        description="Filter jobs by status (e.g. 'started', 'completed', 'error')",
    ),
):
    """Fetches all agent execution jobs associated with a given session handle."""
    query = db.query(AgentJob).filter(AgentJob.session_id == session_id)

    if status:
        query = query.filter(AgentJob.status == status)

    jobs = query.order_by(AgentJob.created_at.asc()).all()

    return {
        "session_id": session_id,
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
