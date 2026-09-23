"""
Visual Agent Forge - Dashboard Router
=====================================
GET /api/v1/dashboard: flow runs and chat jobs of the last days, what waits
for a person and model usage of the current project.
"""

from __future__ import annotations

import asyncio
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, Query

from visual_agent_forge import setup_check
from visual_agent_forge.config import settings

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.services.dashboard_service import build_dashboard, cleanup, project_stats
from visual_agent_forge.backend.services.flows.flow_run_manager import flow_run_manager
from visual_agent_forge.schemas.dashboard import (
    CleanupRequest,
    CleanupResponse,
    DashboardResponse,
    ModelStatus,
    OllamaStatus,
    SystemInfo,
)

router = APIRouter()


def _version() -> str:
    try:
        return version("visual-agent-forge")
    except PackageNotFoundError:
        return "dev"


@router.get("/system", response_model=SystemInfo, summary="Ollama, models and project statistics")
async def get_system(project: CurrentProject) -> SystemInfo:
    status, stats = await asyncio.gather(
        setup_check.check_async(), asyncio.to_thread(project_stats, project)
    )
    return SystemInfo(
        version=_version(),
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
    return await asyncio.to_thread(
        build_dashboard, project.db_path, approval_registry.pending(), days, limit
    )


@router.post("/cleanup", response_model=CleanupResponse, summary="Remove old entries from the run history")
async def cleanup_history(req: CleanupRequest, project: CurrentProject) -> CleanupResponse:
    """Deletes finished (optionally also waiting) flow runs and finished job
    records. Sessions, chat histories, work files and usage data stay."""
    return await asyncio.to_thread(cleanup, project.db_path, req, flow_run_manager.active_ids())
