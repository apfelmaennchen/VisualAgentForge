"""
Visual Agent Forge - Dashboard Router
=====================================
GET /api/v1/dashboard: flow runs and chat jobs of the last days, what waits
for a person and model usage of the current project.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query

from visual_agent_forge import setup_check
from visual_agent_forge import APP_VERSION
from visual_agent_forge.config import settings

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.services.job_slots import job_slots
from visual_agent_forge.backend.services.flows.trigger_service import trigger_service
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
    status, stats = await asyncio.gather(
        setup_check.check_async(), asyncio.to_thread(project_stats, project)
    )
    return SystemInfo(
        version=APP_VERSION,
        vaf_dir=str(settings.VAF_DIR),
        ollama=OllamaStatus(
            url=status.ollama_url,
            reachable=status.reachable,
            error=status.error,
            models=[
                ModelStatus(role=m.role, name=m.name, required=m.required, purpose=m.purpose,
                            installed=m.installed)
                for m in status.models
            ],
        ),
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
    dashboard.scheduled = trigger_service.next_fires(project)
    return dashboard


@router.post("/cleanup", response_model=CleanupResponse, summary="Remove old entries from the run history")
async def cleanup_history(req: CleanupRequest, project: CurrentProject) -> CleanupResponse:
    """Deletes finished (optionally also waiting) flow runs and finished job
    records. Sessions, chat histories, work files and usage data stay."""
    return await asyncio.to_thread(cleanup, project.db_path, req, flow_run_manager.active_ids())


@router.get("/log", response_model=LogResponse, summary="The newest entries of the VAF log file")
async def get_log(
    project: CurrentProject,
    limit: int = Query(default=300, ge=1, le=5000),
    level: str = Query(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
    contains: str = Query(default="", max_length=200),
) -> LogResponse:
    """The whole application's log (all projects), not only this project's."""
    return await asyncio.to_thread(read_log, settings.LOG_FILE, limit, level, contains)

