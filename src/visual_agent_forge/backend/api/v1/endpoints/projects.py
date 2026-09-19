# backend/api/v1/endpoints/projects.py
import json

from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core.project_loader import (
    CurrentProject,
    create_new_project,
)
from visual_agent_forge.backend.schemas.project import (
    CreateProjectRequest,
    CreateProjectResponse,
    ProjectInfoResponse,
    ResolvedProjectResponse,
)
from visual_agent_forge.config import settings

router = APIRouter()


@router.get("/resolve", response_model=ResolvedProjectResponse)
def resolve_current_project(
    project: CurrentProject,
) -> ResolvedProjectResponse:
    """Resolves the provided X-API-Key header and returns the project metadata and directory paths."""
    return project


@router.post("/", response_model=CreateProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(req: CreateProjectRequest) -> CreateProjectResponse:
    """Creates a new project directory structure, copies default templates, initializes Git, and sets up the database."""
    try:
        return create_new_project(req)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.get("/", response_model=list[ProjectInfoResponse])
def list_projects() -> list[ProjectInfoResponse]:
    """Lists all registered projects without exposing sensitive API key hashes."""
    if not settings.PROJECTS_JSON.exists():
        return []

    with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    projects_list: list[ProjectInfoResponse] = []
    for proj_id, info in data.get("projects", {}).items():
        projects_list.append(ProjectInfoResponse(
            id=info["id"],
            name=info["name"],
            slug=info["slug"],
            path=info["path"],
            created_at=info.get("created_at", "")
        ))

    return projects_list