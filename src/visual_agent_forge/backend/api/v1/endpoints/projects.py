# backend/api/v1/endpoints/projects.py
from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core import examples
from visual_agent_forge.backend.core.project_loader import (
    CurrentProject,
    create_new_project,
    project_info,
)
from visual_agent_forge.schemas.projects import CreateProjectRequest, CreateProjectResponse, ExamplePack, ProjectInfo

router = APIRouter()


@router.get("/resolve", response_model=ProjectInfo)
def resolve_current_project(project: CurrentProject) -> ProjectInfo:
    """Resolves the provided X-API-Key header and returns the project metadata and directory paths."""
    return project_info(project)


@router.get("/examples", response_model=list[ExamplePack])
def list_example_packs() -> list[ExamplePack]:
    """The example packs a new project can get (the core comes always)."""
    return [ExamplePack(name=name, title=pack.get("title", name), description=pack.get("description", ""))
            for name, pack in examples.listed().items()]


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
