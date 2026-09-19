# backend/schemas/files.py

from enum import Enum
from typing import Optional
from pydantic import BaseModel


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
    relative_path: str
    absolute_path: str
    project_id: str
    session_id: Optional[str] = None