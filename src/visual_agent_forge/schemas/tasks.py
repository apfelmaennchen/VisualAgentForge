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
    task_id: str = Field(..., description="Path in tasks/ without .md, e.g. 'research/brief'")
    name: str
    description: str = ""
    input_variables: list[str] = Field(default_factory=list)
    output_format: str = "text"


class TaskSummaryListResponse(BaseModel):
    tasks: list[TaskSummary]


class TaskPromptRequest(BaseModel):
    inputs: dict[str, str] = Field(default_factory=dict)


class TaskPromptResponse(BaseModel):
    prompt: str
