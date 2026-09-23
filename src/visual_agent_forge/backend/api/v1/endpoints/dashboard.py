"""
Visual Agent Forge - Dashboard Router
=====================================
GET /api/v1/dashboard: flow runs and chat jobs of the last days, what waits
for a person and model usage of the current project.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.services.dashboard_service import build_dashboard
from visual_agent_forge.schemas.dashboard import DashboardResponse

router = APIRouter()


@router.get("", response_model=DashboardResponse, summary="Runs, jobs, waiting items and usage")
async def get_dashboard(
    project: CurrentProject,
    days: int = Query(default=7, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=500),
) -> DashboardResponse:
    return await asyncio.to_thread(
        build_dashboard, project.db_path, approval_registry.pending(), days, limit
    )
