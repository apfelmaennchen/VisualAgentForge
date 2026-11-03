"""
Visual Agent Forge - Task contracts
===================================
What the task list (GET /api/v1/tasks) tells the UI, and the task prompt
for the chat (POST /api/v1/tasks/{task_id}/prompt): the task's template
with the user's inputs, rendered like in a flow step.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class TaskSummary(BaseModel):
    task_id: str = Field(..., description="The file name without .md, e.g. 'brief'")
    name: str
    file_name: str = Field("", description="Path below tasks/, e.g. 'research/brief.md' (files may sit in sub-folders)")
    description: str = ""
    input_variables: list[str] = Field(default_factory=list)
    output_format: str = "text"
    builtin: bool = Field(False, description="Ships with VAF; saving it makes a project copy that replaces it")
    overridden: bool = Field(False, description="Built in, and the project has its own copy")


class TaskSummaryListResponse(BaseModel):
    tasks: list[TaskSummary]


class TaskPromptRequest(BaseModel):
    inputs: dict[str, str] = Field(default_factory=dict)


class TaskPromptResponse(BaseModel):
    prompt: str
