"""
Visual Agent Forge - Project contracts
======================================
Creating a project (POST /api/v1/projects/) and resolving an API key to its
project (GET /api/v1/projects/resolve). The project at run time, with its
.env, is backend.schemas.project.ProjectContext; it never goes over the API.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CreateProjectRequest(BaseModel):
    name: str = Field(..., examples=["My Agent Project"])
    slug: str = Field(
        ...,
        examples=["my_agent_project"],
        description="Folder name: lower-case letters, digits, '_' and '-'",
        pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$",
    )
    examples: list[str] = Field(
        default_factory=list,
        examples=[["mail", "arbeitszeugnis"]],
        description="Example packs to add (GET /projects/examples); the core comes always",
    )


class ExamplePack(BaseModel):
    """An example pack a project can get: its name for requests and the CLI,
    a title and a description for the dialog."""

    name: str
    title: str
    description: str = ""


class CreateProjectResponse(BaseModel):
    project_id: str
    name: str
    slug: str
    path: str
    api_key: str = Field(..., description="Shown once; the backend keeps only its hash")
    message: str


class ProjectInfo(BaseModel):
    """A project's name and folders; never its .env values."""

    id: str
    name: str
    slug: str
    path: str
    db_path: str
    workbench_dir: str
    knowledge_dir: str
    skills_dir: str
    agents_dir: str
    tasks_dir: str
    flows_dir: str
