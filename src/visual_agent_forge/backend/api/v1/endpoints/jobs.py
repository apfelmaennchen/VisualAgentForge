"""
Visual Agent Forge - Agent Execution Router & Worker
=====================================================
Starts agent jobs (the worker is in services/job_service.py), lists and
cancels them, streams their steps (SSE) and takes approval decisions.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import job_from_request
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.schemas.job_stream_event import (
    ApprovalDecisionRequest,
    ErrorEvent,
    StepApproval,
    StopEvent,
)
from visual_agent_forge.schemas.jobs import (
    ApprovalDecisionResponse,
    FINAL_JOB_STATUSES,
    JOB_CANCELLED,
    JOB_COMPLETED,
    JOB_ERROR,
    JobCancelResponse,
    JobCleanupResponse,
    JobInfo,
    JobListResponse,
    JobRequest,
    JobStartResponse,
    ModelRequest,
)
from visual_agent_forge.backend.services import model_requests
from visual_agent_forge.backend.services.job_service import RUNNING_TASKS, run_in_background

router = APIRouter()

# --------------------------------------------------------------------------
# 1. Base Actions (Full Path: /jobs/run)
# --------------------------------------------------------------------------


@router.post("/run", response_model=JobStartResponse)
async def start_job(
    req: JobRequest,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
) -> JobStartResponse:
    """Resolves job context via factory and dispatches background worker execution."""
    try:
        job_ctx = job_from_request(req, project)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        )
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(e)
        )

    background_tasks.add_task(run_in_background, job_ctx)

    return JobStartResponse(job_id=job_ctx.job_id, project_slug=project.slug)


# --------------------------------------------------------------------------
# 2. Static Collections (Full Paths: GET /jobs, DELETE /jobs/cleanup)
# --------------------------------------------------------------------------


def _job_info(job: AgentJob) -> JobInfo:
    return JobInfo.model_validate(job, from_attributes=True)


@router.get("", response_model=JobListResponse)
async def list_jobs(
    project: CurrentProject,
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    job_status: str | None = Query(default=None, alias="status"),
    session_id: str | None = Query(default=None),
) -> JobListResponse:
    """Retrieves a paginated list of agent jobs for the current project scope,
    optionally of one session (e.g. to find the job a flow runs in it)."""
    query = db.query(AgentJob)

    if job_status:
        query = query.filter(AgentJob.status == job_status)
    if session_id:
        query = query.filter(AgentJob.session_id == session_id)

    total_count = query.count()
    jobs = (
        query.order_by(AgentJob.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return JobListResponse(total=total_count, limit=limit, offset=offset, jobs=[_job_info(j) for j in jobs])


@router.delete("/cleanup", response_model=JobCleanupResponse)
async def cleanup_finished_jobs(
    project: CurrentProject,
    db: Session = Depends(get_db),
    include_errors: bool = Query(
        default=True,
        description="If True, cleans up 'error' jobs alongside 'completed' and 'cancelled'.",
    ),
) -> JobCleanupResponse:
    """Deletes all completed (and optionally failed/cancelled) agent jobs from the database."""
    target_statuses = [JOB_COMPLETED, JOB_CANCELLED]
    if include_errors:
        target_statuses.append(JOB_ERROR)

    deleted_count = (
        db.query(AgentJob)
        .filter(AgentJob.status.in_(target_statuses))
        .delete(synchronize_session=False)
    )
    db.commit()

    return JobCleanupResponse(deleted_jobs_count=deleted_count, cleared_statuses=target_statuses)


def _own_job_ids(db: Session, job_ids: set[str]) -> set[str]:
    """The ones among job_ids that are jobs of this project (the approval
    registry is shared by all projects of the process)."""
    if not job_ids:
        return set()
    return {row[0] for row in db.query(AgentJob.id).filter(AgentJob.id.in_(job_ids)).all()}


@router.get("/approvals", response_model=list[StepApproval])
async def list_pending_approvals(project: CurrentProject, db: Session = Depends(get_db)) -> list[StepApproval]:
    """Tool calls of this project's jobs waiting for a person's decision."""
    pending = approval_registry.pending()
    own = _own_job_ids(db, {p.job_id for p in pending})
    return [
        StepApproval(approval_id=p.approval_id, job_id=p.job_id, tool=p.tool, args=p.args, reason=p.reason)
        for p in pending if p.job_id in own
    ]


# --------------------------------------------------------------------------
# 3. Dynamic Path Parameters (GET /jobs/{job_id}, POST /jobs/{job_id}/cancel, GET /jobs/{job_id}/stream)
# --------------------------------------------------------------------------


@router.get("/{job_id}", response_model=JobInfo)
async def get_job_status(
    job_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
) -> JobInfo:
    """Fetches status and metadata for a specific agent execution job."""
    job = db.query(AgentJob).filter(AgentJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    return _job_info(job)


@router.get("/{job_id}/model_request", response_model=ModelRequest)
async def get_model_request(job_id: str, project: CurrentProject) -> ModelRequest:
    """The job's newest call to the model, word for word, from this
    process's memory (not stored)."""
    request = model_requests.last(job_id)
    if request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not kept: VAF keeps the last model call of the newest jobs in memory only "
                   "(gone after a restart, absent for runs of `vaf` on the command line).",
        )
    return request


@router.post("/{job_id}/cancel", response_model=JobCancelResponse)
async def cancel_job(
    job_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
) -> JobCancelResponse:
    """Cancels/stops an actively running agent job."""
    job = db.query(AgentJob).filter(AgentJob.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )

    if job.status in FINAL_JOB_STATUSES:
        return JobCancelResponse(
            job_id=job_id, status=str(job.status), message=f"Job is already finished with status '{job.status}'."
        )

    task = RUNNING_TASKS.get(job_id)
    if task and not task.done():
        task.cancel()

    return JobCancelResponse(job_id=job_id, status=JOB_CANCELLED, message=f"Job '{job_id}' cancellation requested.")


@router.post("/{job_id}/approvals/{approval_id}", response_model=ApprovalDecisionResponse)
async def decide_approval(
    job_id: str,
    approval_id: str,
    req: ApprovalDecisionRequest,
    project: CurrentProject,
    db: Session = Depends(get_db),
) -> ApprovalDecisionResponse:
    """Approves or rejects a waiting tool call; the job continues right away."""
    if not _own_job_ids(db, {job_id}) or not approval_registry.decide(job_id, approval_id, req.approved, req.comment):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pending approval with this id (already decided, expired or job ended).",
        )
    return ApprovalDecisionResponse(approval_id=approval_id, status="approved" if req.approved else "rejected")


def _serialize_event(event: Any) -> tuple[str, str | None]:
    """(JSON, event type). Values without a JSON form (e.g. raw objects a
    model client put into telemetry) are sent as text instead of failing."""
    if isinstance(event, BaseModel):
        event_type = getattr(event, "type", None) or getattr(event, "phase_type", None)
        return event.model_dump_json(exclude_none=True, fallback=str), event_type
    event_type = event.get("type") if isinstance(event, dict) else None
    return json.dumps(jsonable_encoder(event), default=str), event_type


@router.get("/{job_id}/stream")
async def stream_job(
    job_id: str,
    project: CurrentProject,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Server-Sent Events (SSE) endpoint providing real-time stream updates for a job."""

    # A job that already ended publishes nothing any more: end the stream
    # right away instead of sending keep-alives forever. The worker stores
    # the final status before it publishes the stop event, so checking
    # after subscribing cannot miss it. No row yet is normal: the worker
    # writes it after /jobs/run has returned the id.
    q = broadcaster.subscribe(job_id)
    job = db.query(AgentJob).filter(AgentJob.id == job_id).first()
    ended = job is not None and job.status in FINAL_JOB_STATUSES
    ended_reason = JOB_CANCELLED if job is not None and job.status == JOB_CANCELLED else None

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            if ended:
                yield f"data: {StopEvent(reason=ended_reason).model_dump_json(exclude_none=True)}\n\n"
                return
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=2.0)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue

                try:
                    payload_json, event_type = _serialize_event(event)
                except Exception as exc:
                    # Never drop the connection mid-stream: the client would
                    # only see "peer closed connection". Report and end cleanly.
                    logger.error(f"Job {job_id}: could not send stream event: {exc}", exc_info=True)
                    error = ErrorEvent(message=f"The job produced data that could not be sent: {exc}")
                    yield f"data: {error.model_dump_json()}\n\n"
                    yield f"data: {StopEvent().model_dump_json()}\n\n"
                    break

                yield f"data: {payload_json}\n\n"
                if event_type == "stop":
                    break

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