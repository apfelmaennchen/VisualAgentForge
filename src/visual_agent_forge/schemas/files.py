"""
Visual Agent Forge - File API Schemas
=====================================
Contract of /api/v1/files, the one place for the project's file system:
definition files, knowledge files and folders, a session's work files.
Shared by the backend endpoint and the frontend FilesClient (pydantic +
stdlib only, see visual_agent_forge.schemas).
"""

import re
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


_SLUG = re.compile(r"[^a-z0-9_]+")


def definition_slug(name: str) -> str:
    """File name stem for a display name: 'Invoice Check' -> 'invoice_check'.
    The inspector saves a new agent or task under it, and the flow check
    knows a task a draft brings by it."""
    return _SLUG.sub("_", (name or "").strip().lower()).strip("_")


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
    beside: str | None = Field(default=None, description="Knowledge: a file of that name from another source; "
                                                         "it stays, the upload got a free name")


class FolderRequest(BaseModel):
    path: str = Field(..., description="New folder relative to the file type's folder, e.g. 'contracts/2026'")


class FolderResponse(BaseModel):
    path: str = Field(..., description="The folder relative to the file type's folder")


class FolderDeleteResponse(BaseModel):
    removed_from_index: int = Field(
        default=0, description="Knowledge: files whose index entries were removed with the folder"
    )


class FileEntry(BaseModel):
    """One file or folder in a listing of the work or knowledge folder."""

    name: str
    path: str = Field(..., description="Relative to the listed area (workbench/ or knowledge/)")
    is_dir: bool
    size: int = Field(default=0, description="Bytes; for folders the number of entries")
    modified_at: datetime | None = None


class FolderListing(BaseModel):
    area: FileType
    path: str = Field(default="", description="The listed folder, relative to the area; '' is its root")
    entries: list[FileEntry] = Field(default_factory=list, description="Folders first, then files, by name")
    exists: bool = Field(default=True, description="False: the folder does not exist (yet), e.g. a new session's")
