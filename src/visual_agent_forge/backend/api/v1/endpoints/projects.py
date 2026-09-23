# backend/api/v1/endpoints/projects.py
from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core.project_loader import (
    CurrentProject,
    create_new_project,
)
from visual_agent_forge.backend.schemas.project import (
    CreateProjectRequest,
    CreateProjectResponse,
    ResolvedProjectResponse,
)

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
