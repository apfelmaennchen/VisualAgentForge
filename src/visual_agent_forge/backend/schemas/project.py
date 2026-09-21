# backend/schemas/project.py
import os
from pathlib import Path
from typing import Dict, Optional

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

    # Level-3 Secrets isoliert im Speicher
    env_vars: Dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")

    def ensure_directories(self) -> None:
        """Iterates all folders and paths in the context and creates them if non-existent."""
        for field_name, value in self:
            if isinstance(value, (str, Path)):
                path_obj = Path(value)
                if field_name.endswith("_path") or path_obj.suffix:
                    path_obj.parent.mkdir(parents=True, exist_ok=True)
                elif field_name.endswith("_dir") or field_name == "path":
                    path_obj.mkdir(parents=True, exist_ok=True)

    def get_env(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """
        Hierarchischer Lookup:
        1. Level-3 (Project .env)
        2. Level-1 / Level-2 (Process os.environ)
        3. Default Fallback
        """
        if key in self.env_vars:
            return self.env_vars[key]
        return os.environ.get(key, default)

    def get_merged_env(self) -> Dict[str, str]:
        """
        Erstellt ein vollständiges Environment-Dict für Subprozesse.
        Kombiniert os.environ mit den projekt-spezifischen Overrides.
        """
        merged = os.environ.copy()
        merged.update(self.env_vars)
        return merged


class ResolvedProjectResponse(ProjectContext):
    model_config = ConfigDict(extra="ignore")
