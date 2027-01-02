"""
Visual Agent Forge - Dashboard Router
=====================================
GET /api/v1/dashboard: flow runs and chat jobs of the last days, what waits
for a person and model usage of the current project.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from visual_agent_forge import setup_check
from visual_agent_forge import APP_VERSION
from visual_agent_forge.config import settings

from visual_agent_forge.backend.core import project_events
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.services.job_slots import job_slots
from visual_agent_forge.backend.services.flows.trigger_service import trigger_service
from visual_agent_forge.backend.services import router_status
from visual_agent_forge.backend.services.dashboard_service import build_dashboard, cleanup, project_stats
from visual_agent_forge.backend.services.flows.flow_run_manager import flow_run_manager
from visual_agent_forge.backend.services.log_service import read_log
from visual_agent_forge.schemas.dashboard import (
    CleanupRequest,
    CleanupResponse,
    DashboardResponse,
    LogResponse,
    ModelStatus,
    OllamaStatus,
    SystemInfo,
)

router = APIRouter()


@router.get("/system", response_model=SystemInfo, summary="Ollama, models and project statistics")
async def get_system(project: CurrentProject) -> SystemInfo:
    status, stats, router_info = await asyncio.gather(
        setup_check.check_async(), asyncio.to_thread(project_stats, project), router_status.fetch()
    )
    return SystemInfo(
        version=APP_VERSION,
        vaf_dir=str(settings.VAF_DIR),
        ollama=OllamaStatus(
            url=status.ollama_url,
            reachable=status.reachable,
            error=status.error,
            version=status.server_version,
            models=[
                ModelStatus(role=m.role, name=m.name, required=m.required, purpose=m.purpose,
                            installed=m.installed)
                for m in status.models
            ],
        ),
        router=router_info,
        project=stats,
    )


@router.get("", response_model=DashboardResponse, summary="Runs, jobs, waiting items and usage")
async def get_dashboard(
    project: CurrentProject,
    days: int = Query(default=7, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
) -> DashboardResponse:
    dashboard = await asyncio.to_thread(
        build_dashboard, project.db_path, approval_registry.pending(), days, limit,
        None, job_slots.queued(),
    )
    dashboard.triggers, dashboard.triggers_off = await trigger_service.overview(project)
    return dashboard


@router.post("/cleanup", response_model=CleanupResponse, summary="Remove old entries from the run history")
async def cleanup_history(req: CleanupRequest, project: CurrentProject) -> CleanupResponse:
    """Deletes finished (optionally also waiting) flow runs and finished job
    records. Sessions, chat histories, work files and usage data stay."""
    result = await asyncio.to_thread(cleanup, project.db_path, req, flow_run_manager.active_ids())
    project_events.waiting_changed(project.id)  # waiting runs may be gone
    return result


@router.get("/events")
async def stream_events(project: CurrentProject) -> StreamingResponse:
    """SSE stream of the project's changes (ProjectEvent) while the page
    listens: the chat and the waiting badge are told instead of asking."""
    channel = project_events.channel(project.id)
    queue = broadcaster.subscribe(channel)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"data: {event.model_dump_json()}\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            broadcaster.unsubscribe(channel, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/log", response_model=LogResponse, summary="The newest entries of the VAF log file")
async def get_log(
    project: CurrentProject,
    limit: int = Query(default=300, ge=1, le=5000),
    level: str = Query(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
    contains: str = Query(default="", max_length=200),
) -> LogResponse:
    """The whole application's log (all projects), not only this project's."""
    return await asyncio.to_thread(read_log, settings.LOG_FILE, limit, level, contains)

