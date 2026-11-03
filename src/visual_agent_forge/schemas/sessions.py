"""
Visual Agent Forge - Session API Schemas
========================================
Contract of /api/v1/sessions, shared by the backend endpoint and the
frontend SessionsClient (pydantic + stdlib only, see
visual_agent_forge.schemas).
"""

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# A session name typed by a person (an agent's own session, the Workbench's
# session field): also a folder name in the workbench, so no '/' or '..'
SESSION_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class SessionListResponse(BaseModel):
    sessions: list[str]
    count: int


class SubSession(BaseModel):
    """A sub-agent's or a loop iteration's session inside a session: listed
    under it, so what a sub-agent did can be read (audit)."""

    session_id: str
    agent_id: str = ""
    turns: int = 0
    last_at: datetime | None = None
    first_prompt: str = ""


class SessionSummary(BaseModel):
    """A session in the session manager (Dashboard › Sessions): its
    sub-sessions (sub-agents, loop iterations) are counted in and listed
    in `subs`, oldest first."""

    session_id: str
    # chat · flow (a flow run's session) · test (Agents/Tasks/Skills views)
    kind: str = "chat"
    turns: int = 0
    sub_sessions: int = 0
    subs: list[SubSession] = Field(default_factory=list)
    first_at: datetime | None = None
    last_at: datetime | None = None
    first_prompt: str = ""
    files: int = 0
    bytes: int = 0
    archived: bool = False
    running: bool = False


class SessionOverviewResponse(BaseModel):
    sessions: list[SessionSummary] = Field(default_factory=list)


class SessionClearedResponse(BaseModel):
    # Files of the work folder that could not be deleted (e.g. open in
    # another program on Windows), relative to the workbench
    kept_files: list[str] = Field(default_factory=list)


class UIMessageResponse(BaseModel):
    """One message of a session's history, as the chat shows it."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    turn_id: str
    turn_index: int | None = Field(default=None, description="Number of the turn in its session (1, 2, …)")
    step_index: int
    role: str
    content: str | None = ""
    steps: list[dict[str, Any]] = Field(default_factory=list)
    status: str = Field(
        default="completed",
        description="running (steps saved while the job works), completed, cancelled, error or interrupted.",
    )
    telemetry: dict[str, Any] | None = Field(
        default=None,
        description="Execution metrics, token counts, and telemetry data for this turn.",
    )

    @field_validator("id", "turn_id", mode="before")
    @classmethod
    def _ids_as_text(cls, value: Any) -> str:
        # Database ids are integers; the UI keys its widgets by text
        return "" if value is None else str(value)


class UISessionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    messages: list[UIMessageResponse] = Field(default_factory=list)
