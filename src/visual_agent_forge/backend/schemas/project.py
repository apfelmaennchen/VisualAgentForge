# backend/schemas/project.py
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class CreateProjectRequest(BaseModel):
    name: str = Field(..., example="My Agent Project")
    slug: str = Field(
        ...,
        example="my_agent_project",
        description="Ordnername (ohne Leer- / Sonderzeichen)",
    )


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

    def ensure_directories(self) -> None:
        """Iterates all folders and paths in the contect and creates them if non-existent."""
        for field_name, value in self:
            if isinstance(value, (str, Path)):
                path_obj = Path(value)
                # For a file path the create the parent folder
                if field_name.endswith("_path") or path_obj.suffix:
                    path_obj.parent.mkdir(parents=True, exist_ok=True)
                elif field_name.endswith("_dir") or field_name == "path":
                    path_obj.mkdir(parents=True, exist_ok=True)


class ResolvedProjectResponse(ProjectContext):
    model_config = ConfigDict(extra="ignore")
