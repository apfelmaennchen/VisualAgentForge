"""
Visual Agent Forge - File API Schemas
=====================================
Contract of /api/v1/files, the one place for the project's file system:
definition files, knowledge files and folders, a session's work files.
Shared by the backend endpoint and the frontend FilesClient (pydantic +
stdlib only, see visual_agent_forge.schemas).
"""

from enum import Enum

from pydantic import BaseModel, Field


class FileType(str, Enum):
    WORKBENCH = "workbench"
    KNOWLEDGE = "knowledge"
    SKILLS = "skills"
    AGENTS = "agents"
    TASKS = "tasks"
    FLOWS = "flows"


class UploadResponse(BaseModel):
    filename: str
    file_type: FileType
    relative_path: str = Field(..., description="Relative to the project folder")
    project_id: str
    session_id: str | None = None
    replaced: bool = Field(default=False, description="A file of that name existed and was replaced")


class FolderRequest(BaseModel):
    path: str = Field(..., description="New folder relative to the file type's folder, e.g. 'contracts/2026'")


class FolderResponse(BaseModel):
    path: str = Field(..., description="The folder relative to the file type's folder")


class FolderDeleteResponse(BaseModel):
    removed_from_index: int = Field(
        default=0, description="Knowledge: files whose index entries were removed with the folder"
    )
