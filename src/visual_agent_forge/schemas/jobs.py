"""
Visual Agent Forge - Job API Schemas
====================================
Request/response contract for POST /api/v1/jobs/run, shared by the backend
endpoint and the frontend JobsClient (pydantic + stdlib only, see
visual_agent_forge.schemas).
"""

from typing import Any, Dict, Optional, Union

from pydantic import AliasChoices, BaseModel, Field, model_validator


class JobRequest(BaseModel):
    session_id: str
    agent_id: str = Field(
        ...,
        validation_alias=AliasChoices("agent_id", "agent"),
        description="ID of the executing agent (required)",
    )
    task_id: Optional[str] = Field(
        None, validation_alias=AliasChoices("task_id", "task")
    )
    prompt: Optional[str] = None
    images: list[str] | None = Field(
        default=None, description="List of file paths or Base64-encoded image strings."
    )
    task_inputs: Optional[Dict[str, Any]] = Field(default_factory=dict)
    response_format: Optional[Union[Dict[str, Any], str]] = None

    @model_validator(mode="after")
    def validate_payload(self) -> "JobRequest":
        # Either a predefined task OR a free prompt must be given
        if not self.task_id and not self.prompt:
            raise ValueError("Must provide either 'task_id' OR 'prompt'.")

        if self.task_id and self.prompt:
            raise ValueError("Cannot provide both 'task_id' and 'prompt'. Choose one.")

        return self


class JobStartResponse(BaseModel):
    """Response of POST /api/v1/jobs/run."""

    job_id: str
    project_slug: str
    status: str = "started"
