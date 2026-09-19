"""
Visual Agent Forge - Agent Execution Router & Worker
=====================================================
FastAPI API router for dispatching asynchronous agent execution jobs.
Provides SSE endpoints for real-time stream updates and background worker
logic for agent lifecycle orchestration, state sequencing, and turn history persistence.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted (Refactored, documented, and verified manually)
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobExecutionFactory
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.schemas.jobs import JobRequest
from visual_agent_forge.backend.services.job_service import RUNNING_TASKS, run_agent_worker

# Set prefix and tags at router instantiation
router = APIRouter()

# --------------------------------------------------------------------------
# 1. Base Actions (Full Path: /jobs/run)
# --------------------------------------------------------------------------

@router.post("/run")
async def start_job(
    req: JobRequest,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
    db: Session = Depends(get_db),
):
    project_dir = Path(project.path)

    job_ctx = JobExecutionFactory.resolve_job(req, project_dir)
    job_id = f"job-{uuid4().hex[:10]}"

    try:
        new_job = AgentJob(
            id=job_id,
            session_id=req.session_id,
            agent_id=job_ctx.agent_id,
            status="started",
        )
        db.add(new_job)
        db.commit()
    except Exception:
        db.rollback()
        raise

    background_tasks.add_task(
        run_agent_worker,
        job_id,
        job_ctx.agent_id,
        job_ctx.prompt,
        req.session_id,
        project,
        job_ctx.response_format,
    )

    return {
        "job_id": job_id,
        "project_slug": project.slug,
        "status": "started",
    }


# --------------------------------------------------------------------------
# 2. Static Collections (Full Paths: GET /jobs, DELETE /jobs/cleanup)
# MUST come before parameterized /{job_id} routes!
# --------------------------------------------------------------------------


@router.get("")
async def list_jobs(
    project: CurrentProject,
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
):
    """Retrieves a paginated list of agent jobs for the current project scope."""
    query = db.query(AgentJob)

    if status:
        query = query.filter(AgentJob.status == status)

    total_count = query.count()
    jobs = (
        query.order_by(AgentJob.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    # TODO add the missing jobsResponse schema to be consistent
    return {
        "total": total_count,
        "limit": limit,
        "offset": offset,
        "jobs": [
            {
                "id": job.id,
                "session_id": job.session_id,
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


@router.delete("/cleanup")
async def cleanup_finished_jobs(
    project: CurrentProject,
    db: Session = Depends(get_db),
    include_errors: bool = Query(
        default=True,
        description="Falls True, werden neben 'completed' auch 'error'-Jobs gelöscht."
    ),
):
    """Löscht alle abgeschlossenen (und optional fehlgeschlagenen) Agent Jobs aus der Datenbank."""
    target_statuses = ["completed", "cancelled"]
    if include_errors:
        target_statuses.append("error")

    deleted_count = (
        db.query(AgentJob)
        .filter(AgentJob.status.in_(target_statuses))
        .delete(synchronize_session=False)
    )
    db.commit()

    return {
        "status": "success",
        "deleted_jobs_count": deleted_count,
        "cleared_statuses": target_statuses,
    }


# --------------------------------------------------------------------------
# 3. Dynamic Path Parameters (GET /jobs/{job_id}, POST /jobs/{job_id}/cancel, GET /jobs/{job_id}/stream)
# --------------------------------------------------------------------------

@router.get("/{job_id}")
async def get_job_status(
    job_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
):
    """Fetches status and metadata for a specific agent execution job."""
    job = db.query(AgentJob).filter(AgentJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    return {
        "id": job.id,
        "session_id": job.session_id,
        "agent_id": job.agent_id,
        "status": job.status,
        "result": job.result,
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }


@router.post("/{job_id}/cancel")
async def cancel_job(
    job_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
):
    """Cancels/stops an actively running agent job."""
    job = db.query(AgentJob).filter(AgentJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    if job.status in ("completed", "error", "cancelled"):
        return {
            "status": job.status,
            "message": f"Job is already finished with status '{job.status}'.",
        }

    # Retrieve the running asyncio task and signal cancellation
    task = RUNNING_TASKS.get(job_id)
    if task and not task.done():
        task.cancel()

    return {
        "job_id": job_id,
        "status": "cancelled",
        "message": f"Job '{job_id}' cancellation requested.",
    }


@router.get("/{job_id}/stream")
async def stream_job(
        project: CurrentProject,
        job_id: str
):
    """Server-Sent Events (SSE) endpoint providing real-time updates for a job."""

    async def event_generator():
        q = broadcaster.subscribe(job_id)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=2.0)

                    if isinstance(event, BaseModel):
                        payload_json = event.model_dump_json(exclude_none=True)
                        event_type = getattr(event, "type", None) or getattr(
                            event, "phase_type", None
                        )
                    else:
                        payload_json = json.dumps(jsonable_encoder(event))
                        event_type = (
                            event.get("type")
                            if isinstance(event, dict)
                            else None
                        )

                    yield f"data: {payload_json}\n\n"

                    if event_type == "stop":
                        break

                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"

        except asyncio.CancelledError:
            pass
        finally:
            broadcaster.unsubscribe(job_id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )