from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class CreateProjectRequest(BaseModel):
    name: str = Field(..., example="My Agent Project")
    slug: str = Field(..., example="my_agent_project", description="Ordnername (ohne Leer- / Sonderzeichen)")


class CreateProjectResponse(BaseModel):
    project_id: str
    name: str
    slug: str
    path: str | Path
    api_key: str
    message: str


class ProjectInfoResponse(BaseModel):
    id: str
    name: str
    slug: str
    path: str | Path
    created_at: str


class ProjectContext(BaseModel):
    id: str
    name: str
    slug: str
    path: str | Path
    db_path: str | Path
    workbench_dir: str | Path
    knowledge_dir: str | Path
    skills_dir: str | Path
    agents_dir: str | Path
    tasks_dir: str | Path
    flows_dir: str | Path
    model_config = ConfigDict(extra="allow")

class ResolvedProjectResponse(ProjectContext):
    model_config = ConfigDict(extra="ignore")