"""
Visual Agent Forge - Job API Schemas
====================================
Contract of /api/v1/jobs, shared by the backend endpoint and the frontend
JobsClient (pydantic + stdlib only, see visual_agent_forge.schemas), and
the statuses of a job (the `agent_jobs` table).
"""

from datetime import datetime
from typing import Any, Dict, Optional, Union

from pydantic import AliasChoices, BaseModel, Field, model_validator

# A job is `started` while its worker runs and ends in one of the final
# statuses. The turn it writes has its own statuses (running, ...,
# interrupted), see SessionMessage.status.
JOB_STARTED = "started"
JOB_COMPLETED = "completed"
JOB_ERROR = "error"
JOB_CANCELLED = "cancelled"
FINAL_JOB_STATUSES = (JOB_COMPLETED, JOB_ERROR, JOB_CANCELLED)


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
    status: str = JOB_STARTED


class JobInfo(BaseModel):
    """GET /jobs/{id} and the entries of GET /jobs."""

    id: str
    session_id: str
    agent_id: str
    status: str
    result: Any = None
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class JobListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    jobs: list[JobInfo]


class JobCancelResponse(BaseModel):
    """`status` is the job's final status if it had already ended, else
    `cancelled` (requested: the worker stops at its next step)."""

    job_id: str
    status: str
    message: str


class JobCleanupResponse(BaseModel):
    status: str = "success"
    deleted_jobs_count: int
    cleared_statuses: list[str]


class ApprovalDecisionResponse(BaseModel):
    """POST /jobs/{id}/approvals/{approval_id}."""

    approval_id: str
    status: str  # approved | rejected


class ModelRequestMessage(BaseModel):
    """One message of a model call, as it went to Ollama."""
    role: str
    content: str = ""
    thinking: str = Field(default="", description="The model's earlier thinking sent back (within a turn)")
    tool_calls: list[dict[str, Any]] = Field(default_factory=list, description="{name, arguments} per call")
    tool_name: str = Field(default="", description="For a tool result: the tool it came from")
    images: int = Field(default=0, description="How many images went along (not shown)")
    turn: int | None = Field(default=None, description="The earlier turn of the session it comes from; "
                                                         "none: the system prompt or this answer")


class ModelRequest(BaseModel):
    """The newest call a job made to the model, word for word: what the
    model really got, history shortening included. Kept in the running VAF
    only, not stored: gone after a restart, absent for runs of another
    process (vaf on the command line)."""
    job_id: str
    model: str = ""
    at: datetime
    calls: int = Field(description="How many model calls the job made; this is the last")
    options: Dict[str, Any] = Field(default_factory=dict)
    think: Any = None
    json_format: bool = Field(default=False, description="An answer format (JSON schema) was sent")
    tools: list[str] = Field(default_factory=list, description="The tools offered, by name")
    messages: list[ModelRequestMessage] = Field(default_factory=list)
    earlier_turns: list[int] = Field(default_factory=list, description="The session's earlier turns sent along, by number")
