"""
Visual Agent Forge - Job Stream Event Schema
=============================================
Single source of truth for the SSE wire contract between the backend
(job_service.py / jobs.py) and every consumer (frontend SessionJobStore,
future external clients).

Previously this format was "guessed" independently in three places
(job_service.py when writing, the chat's stream renderer and
session_job_store.py when reading), so a field-name or type mismatch silently went nowhere
(e.g. "thinking_live" was never recognised by the frontend). Both sides now
import these models, so a schema mismatch surfaces as a visible
pydantic.ValidationError instead of an empty UI element.

Lives in visual_agent_forge/schemas/ (sibling of backend/ and frontend/) so
neither side has to import from the other. This module must only depend on
pydantic and the standard library.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

# ---------------------------------------------------------------------------
# Execution steps — mirror StreamSequencer.get_active_steps()/finalize()
# 1:1. StreamSequencer itself keeps using plain dicts (internal domain
# logic, it does not need to know this schema) — validation only happens at
# the wire boundary, when a StreamUpdateEvent is built from them.
# ---------------------------------------------------------------------------


class StepThinking(BaseModel):
    """Completed thinking block."""

    type: Literal["thinking"] = "thinking"
    index: int
    content: str


class StepThinkingLive(BaseModel):
    """Thinking block that is still being streamed live."""

    type: Literal["thinking_live"] = "thinking_live"
    index: int
    content: str


class StepTool(BaseModel):
    """Completed tool execution (tools are not streamed live)."""

    type: Literal["tool"] = "tool"
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: str = ""
    duration: float = 0.0
    is_error: bool = False


class StepApproval(BaseModel):
    """A tool call that waits for (or got) a person's decision. Stays in the
    step list after the decision, so the turn history records who allowed
    or refused what."""

    type: Literal["approval"] = "approval"
    approval_id: str
    job_id: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = Field(default=None, description="Why it asks when the tool alone would not")
    status: Literal["pending", "approved", "rejected", "expired", "cancelled"] = "pending"
    comment: str | None = None


class ApprovalDecisionRequest(BaseModel):
    """Body of POST /jobs/{job_id}/approvals/{approval_id}."""

    approved: bool
    comment: str | None = Field(default=None, description="Optional note for the agent")


class StepContent(BaseModel):
    """Completed final answer text — only appears in the persisted history
    (StreamSequencer.finalize()), NEVER in a running stream_update event."""

    type: Literal["content"] = "content"
    content: str


class StepContentLive(BaseModel):
    """Final answer text that is still being streamed live."""

    type: Literal["content_live"] = "content_live"
    content: str


class StepNotice(BaseModel):
    """A note for the user within a turn: the tool limit was reached
    ("limit"), or how an unfinished turn ended (cancelled, error,
    interrupted; written into the history)."""

    type: Literal["notice"] = "notice"
    status: str
    content: str


Step = Annotated[
    StepThinking | StepThinkingLive | StepTool | StepApproval | StepContent | StepContentLive | StepNotice,
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Top-level SSE events — what is actually sent over GET /jobs/{id}/stream
# as `data: ...` lines.
# ---------------------------------------------------------------------------


class TurnTelemetrySummary(BaseModel):
    """Payload of the "telemetry" field in the final stop event on normal
    completion. On cancellation (StopEvent.reason == "cancelled") telemetry
    is None — there are no final metrics/payload in that case."""

    project: str | None = None
    status: str = "completed"
    payload: Any = None
    steps: list[Step] = Field(default_factory=list)
    metrics: dict[str, Any] | None = None


class StreamUpdateEvent(BaseModel):
    """Intermediate update during execution. `steps` ALWAYS contains the
    complete current state (no delta/append) — consumers diff against
    their last known state themselves."""

    type: Literal["stream_update"] = "stream_update"
    steps: list[Step] = Field(default_factory=list)


class StopEvent(BaseModel):
    """Terminates the stream for good.

    - Normal completion: `telemetry` set, `reason` None.
    - Manual cancellation (stop_execution): `reason="cancelled"`,
      `telemetry` None.
    - After an ErrorEvent: both None (plain end of stream).
    """

    type: Literal["stop"] = "stop"
    telemetry: TurnTelemetrySummary | None = None
    reason: str | None = None


class ErrorEvent(BaseModel):
    """Unhandled error during job execution. The job worker ALWAYS follows
    it with a separate StopEvent (which ends the stream)."""

    type: Literal["error"] = "error"
    message: str


JobStreamEvent = Annotated[
    StreamUpdateEvent | StopEvent | ErrorEvent,
    Field(discriminator="type"),
]

# Instantiated once (building a TypeAdapter is not free) — used by
# jobs_client.py to validate every incoming event.
JobStreamEventAdapter: TypeAdapter[JobStreamEvent] = TypeAdapter(JobStreamEvent)
