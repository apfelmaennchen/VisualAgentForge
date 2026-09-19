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
    FlowExecutorError,
    FlowExecutorService,
)

router = APIRouter()

# Global in-memory store for active and paused execution trackers
TRACKER_STORE: dict[str, FlowExecutionTracker] = {}


def get_flow_executor() -> FlowExecutorService:
    return FlowExecutorService()


CurrentFlowExecutor = Annotated[FlowExecutorService, Depends(get_flow_executor)]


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
    executor: FlowExecutorService,
    flow_id: str,
    session_id: str,
    project_ctx: ProjectContext,
    tracker: FlowExecutionTracker,
    auto_pause_after_step: bool = False,
):
    """Background worker task that drives or resumes the FlowExecutorService loop."""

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

    project_dir = Path(project_ctx.path)

    try:
        flow_config = await asyncio.to_thread(
            lambda: executor.flow_loader.load_flow_by_id(flow_id, project_dir)
        )
        if not flow_config:
            raise FlowExecutorError(f"Flow definition '{flow_id}' could not be loaded.")

        await executor.execute_flow_until_pause(
            tracker=tracker,
            flow_config=flow_config,
            project=project_ctx,
            project_dir=project_dir,
            initial_inputs=getattr(tracker, "initial_inputs", None),
            step_callback=on_step_update,
            auto_pause_after_step=auto_pause_after_step,
        )
    except Exception as exc:
        if hasattr(tracker, "status"):
            tracker.status = FlowStatus.FAILED
        if hasattr(tracker, "error"):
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

    flow_id = getattr(tracker, "flow_id", "")
    total_steps = 0
    if flow_id:
        try:
            flow_config = await asyncio.to_thread(
                lambda: executor.flow_loader.load_flow_by_id(flow_id, project_dir)
            )
            total_steps = len(flow_config.steps) if flow_config and hasattr(flow_config, "steps") else 0
        except Exception:
            total_steps = max(len(tracker.step_results), tracker.current_step_index)

    current_status = getattr(tracker, "status", None)
    if current_status is None:
        if getattr(tracker, "is_completed", False):
            current_status = FlowStatus.COMPLETED
        elif getattr(tracker, "is_paused", False):
            current_status = FlowStatus.PAUSED
        else:
            current_status = FlowStatus.RUNNING

    status_str = current_status.value if hasattr(current_status, "value") else str(current_status)

    return FlowStatusResponse(
        execution_id=execution_id,
        flow_id=flow_id,
        session_id=tracker.session_id,
        status=status_str,
        current_step_index=tracker.current_step_index,
        total_steps=total_steps,
        inputs=getattr(tracker, "initial_inputs", {}),
        outputs=tracker.step_results,
        step_jobs=tracker.step_job_ids,
        error=getattr(tracker, "error", None),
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

    if hasattr(tracker, "request_pause"):
        tracker.request_pause()
    else:
        tracker.is_paused = True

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

    current_status = getattr(tracker, "status", FlowStatus.PAUSED if tracker.is_paused else FlowStatus.RUNNING)
    if tracker.is_paused is False and current_status != FlowStatus.PAUSED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot resume execution with status '{current_status}'. Expected 'paused'.",
        )

    if hasattr(tracker, "request_resume"):
        tracker.request_resume()
    else:
        tracker.is_paused = False

    flow_id = getattr(tracker, "flow_id", "")

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=flow_id,
        session_id=tracker.session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=getattr(tracker, "auto_pause_after_step", False),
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

    if hasattr(tracker, "request_cancel"):
        tracker.request_cancel()
    else:
        tracker.is_paused = True
        if hasattr(tracker, "status"):
            tracker.status = FlowStatus.CANCELLED

    current_status = getattr(tracker, "status", "cancelled")
    status_str = current_status.value if hasattr(current_status, "value") else str(current_status)

    return {
        "execution_id": execution_id,
        "status": status_str,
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
    flow_id = getattr(tracker, "flow_id", "")
    flow_config = await asyncio.to_thread(
        lambda: executor.flow_loader.load_flow_by_id(flow_id, project_dir)
    )

    if req.step_index < 0 or req.step_index >= len(flow_config.steps):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid step_index {req.step_index}. Valid range is 0 to {len(flow_config.steps) - 1}.",
        )

    if hasattr(tracker, "restart_from_step"):
        tracker.restart_from_step(req.step_index, flow_steps=flow_config.steps)
    else:
        tracker.current_step_index = req.step_index
        tracker.is_completed = False
        tracker.is_paused = False

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=flow_id,
        session_id=tracker.session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=getattr(tracker, "auto_pause_after_step", False),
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
    project_dir = Path(project.path)

    flow_config = await asyncio.to_thread(
        lambda: executor.flow_loader.load_flow_by_id(flow_id, project_dir)
    )
    if not flow_config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flow definition '{flow_id}' not found in project.",
        )

    tracker = executor.create_tracker(flow=flow_config, session_id=session_id)
    execution_id = tracker.execution_id

    setattr(tracker, "flow_id", flow_id)
    setattr(tracker, "initial_inputs", req.initial_inputs or {})
    setattr(tracker, "auto_pause_after_step", auto_pause_after_step)

    TRACKER_STORE[execution_id] = tracker

    background_tasks.add_task(
        _run_flow_background_task,
        executor=executor,
        flow_id=flow_id,
        session_id=session_id,
        project_ctx=project,
        tracker=tracker,
        auto_pause_after_step=auto_pause_after_step,
    )

    current_status = getattr(tracker, "status", FlowStatus.RUNNING)
    status_str = current_status.value if hasattr(current_status, "value") else str(current_status)

    return {
        "execution_id": execution_id,
        "flow_id": flow_id,
        "session_id": session_id,
        "status": status_str,
    }