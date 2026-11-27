"""
Visual Agent Forge - Flow Execution Router
===========================================
FastAPI router for flow definitions and flow runs: list/get flows, start a
run, query/list runs, control them (pause, resume, cancel, restart) and
stream their state via SSE; list, switch and fire the flows' triggers.

The addressable flow id is the flow file name without .md / .flow.md.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.flows.flow_loader_service import (
    FlowLoaderError,
    FlowNotFoundError,
)
from pydantic import ValidationError

from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_draft import check_text
from visual_agent_forge.backend.services.flows.flow_run_manager import (
    FlowCheckFailed,
    FlowInputInvalid,
    FlowRunConflict,
    FlowRunNotFound,
    flow_channel,
    flow_run_manager,
)
from visual_agent_forge.schemas.flow_runs import (
    FlowInputRequest,
    FlowRestartRequest,
    FlowRunRequest,
    FlowRunResponse,
    FlowRunState,
    FlowRunSummary,
    FlowSnapshotEvent,
    FlowStopEvent,
    RunRecordResponse,
)
from visual_agent_forge.backend.services.flows.trigger_service import (
    TriggerNotFound,
    TriggerSetupError,
    trigger_channel,
    trigger_service,
)
from visual_agent_forge.schemas.triggers import TriggerFireInfo, TriggerInfo, TriggerUpdateRequest
from visual_agent_forge.schemas.flows import (
    FlowCheckRequest,
    FlowCheckResponse,
    FlowInfo,
    FlowProblem,
)

router = APIRouter()
manager = flow_run_manager


def _response(run: FlowRunState) -> FlowRunResponse:
    return FlowRunResponse(
        execution_id=run.execution_id,
        flow_id=run.flow_id,
        session_id=run.session_id,
        status=run.status,
    )


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (FlowRunNotFound, FlowNotFoundError)):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Not found: {exc}")
    if isinstance(exc, FlowCheckFailed):
        return HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "The flow has mapping errors and was not started.",
                "problems": [p.model_dump() for p in exc.problems],
            },
        )
    if isinstance(exc, FlowInputInvalid):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if isinstance(exc, FlowRunConflict):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, FlowLoaderError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def _sse(event: BaseModel) -> str:
    # fallback=str: step results can be arbitrary script return values
    return f"data: {event.model_dump_json(fallback=str)}\n\n"


# --------------------------------------------------------------------------
# 1. Flow definitions
# --------------------------------------------------------------------------


@router.get("", response_model=list[FlowInfo], summary="List flow definitions")
async def list_flows(project: CurrentProject) -> list[FlowInfo]:
    return await asyncio.to_thread(
        manager.executor.flow_loader.list_flow_infos, Path(project.path)
    )


@router.post("/check", response_model=FlowCheckResponse, summary="Check a flow for mapping errors")
async def check_flow_text(req: FlowCheckRequest, project: CurrentProject) -> FlowCheckResponse:
    """Checks flow file content (e.g. unsaved editor content) for variable
    mapping problems. With `inputs`, referenced flow inputs must be present."""
    if req.whole:
        problems = await asyncio.to_thread(check_text, req.text, project, req.flow_id or "flow",
                                           set(req.new_tasks), req.task_files, req.agent_files)
        return FlowCheckResponse(problems=problems)
    loader = manager.executor.flow_loader
    try:
        config = await asyncio.to_thread(loader.load_flow_from_text, req.text, req.flow_id or "flow")
    except ValidationError:
        # Schema errors are reported by the editor itself
        return FlowCheckResponse(problems=[])
    except Exception as exc:
        return FlowCheckResponse(problems=[FlowProblem(severity="error", message=str(exc))])
    problems = await asyncio.to_thread(check_flow, config, project, req.inputs)
    return FlowCheckResponse(problems=problems)


# --------------------------------------------------------------------------
# 2. Flow runs (static paths before /{flow_id})
# --------------------------------------------------------------------------


@router.get(
    "/executions", response_model=list[FlowRunSummary], summary="List flow runs"
)
async def list_runs(
    project: CurrentProject,
    flow_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
) -> list[FlowRunSummary]:
    return await manager.list(project, flow_id=flow_id, limit=limit)


@router.get(
    "/executions/{execution_id}",
    response_model=FlowRunState,
    summary="Full state of a flow run",
)
async def get_run(execution_id: str, project: CurrentProject) -> FlowRunState:
    try:
        return await manager.get(project, execution_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete("/executions/{execution_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(execution_id: str, project: CurrentProject) -> None:
    """Removes a run from the run history (its session and jobs are kept)."""
    try:
        await manager.delete(project, execution_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/executions/{execution_id}/record", response_model=RunRecordResponse,
             summary="The run record: what happened in the run, as Markdown")
async def run_record(execution_id: str, project: CurrentProject) -> RunRecordResponse:
    """Puts the record together from the run, its agent turns and the tool
    call log, and writes it into the run's work folder (also done when a run ends)."""
    try:
        markdown, path = await manager.record(project, execution_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    workbench = Path(project.workbench_dir).resolve()
    shown = path.resolve().relative_to(workbench).as_posix() if path.resolve().is_relative_to(workbench) else path.name
    return RunRecordResponse(execution_id=execution_id, markdown=markdown, path=shown)


@router.post("/executions/{execution_id}/pause", response_model=FlowRunResponse)
async def pause_run(execution_id: str, project: CurrentProject) -> FlowRunResponse:
    """Pauses the run after the currently executing top-level step."""
    try:
        return _response(manager.request_pause(project, execution_id))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/executions/{execution_id}/resume",
    response_model=FlowRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_run(execution_id: str, project: CurrentProject) -> FlowRunResponse:
    """Continues a paused or failed run at its current step (a failed step is retried)."""
    try:
        return _response(await manager.resume(project, execution_id))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/executions/{execution_id}/cancel", response_model=FlowRunResponse)
async def cancel_run(execution_id: str, project: CurrentProject) -> FlowRunResponse:
    """Cancels a run; a running agent step's job is cancelled as well."""
    try:
        return _response(await manager.cancel(project, execution_id))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/executions/{execution_id}/restart",
    response_model=FlowRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def restart_run(
    execution_id: str, req: FlowRestartRequest, project: CurrentProject
) -> FlowRunResponse:
    """Forgets the results from the given top-level step on and runs again from there."""
    try:
        return _response(await manager.restart(project, execution_id, req))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/executions/{execution_id}/input",
    response_model=FlowRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_input(
    execution_id: str, req: FlowInputRequest, project: CurrentProject
) -> FlowRunResponse:
    """Answers a step that awaits input (HITL) and continues the run.
    422 if the values do not match the step's form."""
    try:
        return _response(await manager.submit_input(project, execution_id, req))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/executions/{execution_id}/stream")
async def stream_run(execution_id: str, project: CurrentProject) -> StreamingResponse:
    """SSE stream of a run: first a snapshot of the full state, then step and
    status events until a stop event (run finished, paused or failed)."""
    channel = flow_channel(execution_id)
    # Subscribe before taking the snapshot so no event can fall in between.
    queue = broadcaster.subscribe(channel)
    try:
        run = await manager.get(project, execution_id)
    except Exception as exc:
        broadcaster.unsubscribe(channel, queue)
        raise _http_error(exc) from exc

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            yield _sse(FlowSnapshotEvent(run=run))
            if not manager.is_active(execution_id):
                yield _sse(FlowStopEvent(status=run.status, error=run.error))
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=2.0)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(event)
                if isinstance(event, FlowStopEvent):
                    break
        except asyncio.CancelledError:
            pass
        finally:
            broadcaster.unsubscribe(channel, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --------------------------------------------------------------------------
# 3. Dynamic flow paths
# --------------------------------------------------------------------------


@router.get("/{flow_id}", response_model=FlowInfo, summary="Get a flow definition")
async def get_flow(flow_id: str, project: CurrentProject) -> FlowInfo:
    try:
        return await asyncio.to_thread(
            manager.executor.flow_loader.get_flow_info, flow_id, Path(project.path)
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/{flow_id}/run",
    response_model=FlowRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a new flow run in the background",
)
async def run_flow(
    flow_id: str, req: FlowRunRequest, project: CurrentProject
) -> FlowRunResponse:
    try:
        return _response(await manager.start(project, flow_id, req))
    except Exception as exc:
        raise _http_error(exc) from exc


# --------------------------------------------------------------------------
# 4. Triggers (the flow's `triggers:`, switched on here)
# --------------------------------------------------------------------------


@router.get("/{flow_id}/triggers", response_model=list[TriggerInfo], summary="The flow's triggers")
async def list_triggers(flow_id: str, project: CurrentProject) -> list[TriggerInfo]:
    try:
        return await trigger_service.list(project, flow_id)
    except Exception as exc:
        raise _trigger_error(exc) from exc


@router.get("/{flow_id}/triggers/stream")
async def stream_triggers(flow_id: str, project: CurrentProject) -> StreamingResponse:
    """SSE stream of what the flow's triggers do (TriggerEvent), while the
    client listens: the run view follows a run a trigger started, without
    asking every few seconds."""
    channel = trigger_channel(project.id, flow_id)
    queue = broadcaster.subscribe(channel)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(event)
        except asyncio.CancelledError:
            pass
        finally:
            broadcaster.unsubscribe(channel, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.put("/{flow_id}/triggers/{trigger_id}", response_model=TriggerInfo,
            summary="Switch a trigger on or off")
async def update_trigger(flow_id: str, trigger_id: str, req: TriggerUpdateRequest,
                         project: CurrentProject) -> TriggerInfo:
    try:
        return await trigger_service.set_enabled(project, flow_id, trigger_id, req.enabled)
    except Exception as exc:
        raise _trigger_error(exc) from exc


@router.post("/{flow_id}/triggers/{trigger_id}/fire", response_model=TriggerFireInfo,
             summary="Fire a trigger now (a test: its inputs and session, on or off)")
async def fire_trigger(flow_id: str, trigger_id: str, project: CurrentProject) -> TriggerFireInfo:
    try:
        return await trigger_service.fire_now(project, flow_id, trigger_id)
    except Exception as exc:
        raise _trigger_error(exc) from exc


@router.post("/{flow_id}/triggers/{trigger_id}/rotate", response_model=TriggerInfo,
             summary="A new URL for a webhook trigger (the old one stops working)")
async def rotate_trigger(flow_id: str, trigger_id: str, project: CurrentProject) -> TriggerInfo:
    try:
        return await trigger_service.rotate(project, flow_id, trigger_id)
    except Exception as exc:
        raise _trigger_error(exc) from exc


def _trigger_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TriggerNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, TriggerSetupError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return _http_error(exc)
