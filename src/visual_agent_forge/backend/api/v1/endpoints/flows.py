"""
Visual Agent Forge - Flow Execution Router
===========================================
FastAPI API router for dispatching, monitoring, and controlling flow executions.
Provides endpoints to list flows, trigger flow executions, query status,
and control lifecycle states (pause, resume, cancel, restart).

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.schemas.flows import (
    FlowExecutionRequest,
    FlowInfo,
    FlowStatus,
    FlowStatusResponse,
)
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.flow_executor_service import (
    FlowExecutionTracker,
    FlowExecutor,
)

router = APIRouter()

# Global in-memory store for active and paused execution trackers
TRACKER_STORE: dict[str, FlowExecutionTracker] = {}


def get_flow_executor() -> FlowExecutor:
    return FlowExecutor()

CurrentFlowExecutor = Annotated[FlowExecutor, Depends(get_flow_executor)]

class RestartRequest(BaseModel):
    step_index: int


def _resolve_project_ctx(project: dict[str, Any]) -> dict[str, Any]:
    """Helper to ensure project_dir and path are normalized across project dicts."""
    project_dir = project.get("project_dir") or project.get("path")
    return {
        **project,
        "project_dir": project_dir,
        "path": project_dir,
    }


async def _run_flow_background_task(
    executor: FlowExecutor,
    flow_id: str,
    session_id: str,
    project_ctx: ProjectContext,
    tracker: FlowExecutionTracker,
    auto_pause_after_step: bool = False,
):
    """Background worker task that drives or resumes the FlowExecutor loop."""

    def on_step_update(
        step_key: str,
        index: int,
        total: int,
        step_result: Any,
        step_status: str,
        job_id: str | None = None,
    ):
        # Hook for broadcasting SSE or WebSocket step lifecycle events
        pass

    try:
        await executor.execute_flow(
            flow_id=flow_id,
            session_id=session_id,
            project=project_ctx,
            tracker=tracker,
            auto_pause_after_step=auto_pause_after_step,
            step_callback=on_step_update,
        )
    except Exception as exc:
        tracker.status = FlowStatus.FAILED
        tracker.error = str(exc)


# --------------------------------------------------------------------------
# 1. Flow Discovery Endpoints
# --------------------------------------------------------------------------

@router.get(
    "",
    response_model=list[FlowInfo],
    summary="List all markdown flow definitions in project",
)
async def list_flows(
    project: CurrentProject,
    executor: CurrentFlowExecutor,
):
    """Discovers and parses all available .flow.md definitions within the project workspace."""

    project_dir = Path(project.path)

    try:
        return await asyncio.to_thread(
            lambda: executor.flow_loader.list_flows_in_project(project_dir)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error loading flow definitions: {str(e)}",
        )


# --------------------------------------------------------------------------
# 2. Flow Execution Lifecycle Control (Static Paths First)
# --------------------------------------------------------------------------

@router.get(
    "/executions/{execution_id}/status",
    response_model=FlowStatusResponse,
    summary="Get flow execution status, results, and step job mappings",
)
async def get_execution_status(
    execution_id: str,
    project: CurrentProject,
    executor: CurrentFlowExecutor,
):
    """Fetches real-time status summary including step results and job IDs for an execution handle."""
    tracker = TRACKER_STORE.get(execution_id)
    if not tracker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found in active store.",
        )

    project_dir = Path(project.path)

    total_steps = 0
    try:
        flow_config = await asyncio.to_thread(
            lambda: executor.flow_loader.load_flow(tracker.flow_id, project_dir)
        )
        total_steps = len(flow_config.steps) if flow_config and hasattr(flow_config, "steps") else 0
    except Exception:
        # Fall back to outputs count if loading the Markdown file fails
        total_steps = max(len(tracker.step_results), tracker.current_step_index)

    return FlowStatusResponse(
        execution_id=tracker.execution_id,
        flow_id=tracker.flow_id,
        session_id=tracker.session_id,
        status=tracker.status.value if hasattr(tracker.status, "value") else str(tracker.status),
        current_step_index=tracker.current_step_index,
        total_steps=total_steps,
        inputs=tracker.initial_inputs,
        outputs=tracker.step_results,
        step_jobs=tracker.step_job_ids,
        error=tracker.error,
    )


@router.post(
    "/executions/{execution_id}/pause",
    summary="Pause execution before the next step starts",
)
async def pause_execution(execution_id: str):
    """Signals an active flow execution to enter PAUSED state upon completing its active step."""
    tracker = TRACKER_STORE.get(execution_id)
    if not tracker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found.",
        )

    tracker.request_pause()
    return {"execution_id": execution_id, "status": "pause_requested"}


@router.post(
    "/executions/{execution_id}/resume",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resume a paused flow execution",
)
async def resume_execution(
    execution_id: str,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
    executor: CurrentFlowExecutor,
):
    """Resumes execution loop for a paused flow from its current step pointer."""
    tracker = TRACKER_STORE.get(execution_id)
    if not tracker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found.",
        )

    if tracker.status != FlowStatus.PAUSED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot resume execution with status '{tracker.status}'. Expected 'paused'.",
        )

    tracker.request_resume()

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=tracker.flow_id,
        session_id=tracker.session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=tracker.auto_pause_after_step,
    )

    return {"execution_id": execution_id, "status": "resuming"}


@router.post(
    "/executions/{execution_id}/cancel",
    summary="Cancel a flow execution",
)
async def cancel_execution(execution_id: str):
    """Triggers cancellation flag on an active or paused flow execution handle."""
    tracker = TRACKER_STORE.get(execution_id)
    if not tracker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found.",
        )

    tracker.request_cancel()
    return {
        "execution_id": execution_id,
        "status": tracker.status.value if hasattr(tracker.status, "value") else str(tracker.status),
    }


@router.post(
    "/executions/{execution_id}/restart",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Rewind flow pointer to step index and resume execution",
)
async def restart_execution_from_step(
    execution_id: str,
    req: RestartRequest,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
    executor: CurrentFlowExecutor,
):
    """Rewinds flow pointer to step_index, purges forward outputs/job IDs, and restarts execution."""
    tracker = TRACKER_STORE.get(execution_id)
    if not tracker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution ID '{execution_id}' not found.",
        )

    project_dir = Path(project.path)
    flow_config = await asyncio.to_thread(
        lambda: executor.flow_loader.load_flow(tracker.flow_id, project_dir)
    )

    if req.step_index < 0 or req.step_index >= len(flow_config.steps):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid step_index {req.step_index}. Valid range is 0 to {len(flow_config.steps) - 1}.",
        )

    tracker.restart_from_step(req.step_index, flow_steps=flow_config.steps)

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=tracker.flow_id,
        session_id=tracker.session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=tracker.auto_pause_after_step,
    )

    return {
        "execution_id": execution_id,
        "status": "restarting",
        "restarted_from_index": req.step_index,
    }


# --------------------------------------------------------------------------
# 3. Dynamic Path Execution Endpoint
# --------------------------------------------------------------------------

@router.post(
    "/{flow_id}/run",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Dispatch a new flow execution in the background",
)
async def run_flow(
    flow_id: str,
    req: FlowExecutionRequest,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
    executor: CurrentFlowExecutor,
    auto_pause_after_step: bool = Query(default=False),
):
    """Instantiates a new FlowExecutionTracker handle and dispatches step orchestration to background tasks."""
    session_id = req.session_id or f"sess_{uuid.uuid4().hex[:8]}"

    tracker = FlowExecutionTracker(
        flow_id=flow_id,
        session_id=session_id,
        auto_pause_after_step=auto_pause_after_step,
        initial_inputs=req.initial_inputs or {},
    )

    TRACKER_STORE[tracker.execution_id] = tracker

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=flow_id,
        session_id=session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=auto_pause_after_step,
    )

    return {
        "execution_id": tracker.execution_id,
        "flow_id": flow_id,
        "session_id": session_id,
        "status": tracker.status.value if hasattr(tracker.status, "value") else str(tracker.status),
    }