"""
Visual Agent Forge - Flow Run Schemas
=====================================
Runtime state of a flow execution ("run") and the SSE wire contract of
GET /api/v1/flows/executions/{execution_id}/stream.

A run is pure orchestration state: which step is where, with which inputs
and results. The actual agent work of each step is a regular job in a
session (see StepRunState.job_id / session_id) and is persisted there.

Step paths
----------
Every executed step has a path that is unique within the run:

- top-level step:          "summarize"
- step inside a loop body: "research_loop[2].websearch"  (iteration index 0-based)
- step inside a condition branch: "route.then.draft" / "route.else.notify"

Paths are the key of FlowRunState.steps, are used in stream events and are
what the UI and restart logic address.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, Field, TypeAdapter


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class FlowRunStatus(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    AWAITING_INPUT = "awaiting_input"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_active(self) -> bool:
        """True while the run's worker is executing steps."""
        return self is FlowRunStatus.RUNNING

    @property
    def can_resume(self) -> bool:
        # A run awaiting input continues through POST .../input instead.
        return self in (FlowRunStatus.PAUSED, FlowRunStatus.FAILED)


class StepRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_INPUT = "awaiting_input"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# ---------------------------------------------------------------------------
# Run state
# ---------------------------------------------------------------------------


class StepTelemetry(BaseModel):
    """What an agent step cost, in short: the point of a flow is to give a
    local model one piece of work at a time, so its card shows how full the
    context got and where the time went (the chat shows the same per turn)."""

    model: str | None = None
    num_ctx: int = Field(default=0, description="The agent's num_ctx; 0: Ollama's default (VAF does not know it)")
    context_tokens: int = Field(default=0, description="Fullest context of any model call (prompt + answer)")
    tokens_in: int = Field(default=0, description="Prompt tokens of all model calls together")
    tokens_out: int = Field(default=0, description="Generated tokens of all model calls together")
    model_calls: int = 0
    model_seconds: float = 0.0
    tool_seconds: float = 0.0
    load_seconds: float = Field(default=0.0, description="Loading the model into memory (a cold start)")
    cut_off: bool = Field(default=False, description="A model call stopped at its length limit")

    @property
    def context_share(self) -> float | None:
        return self.context_tokens / self.num_ctx if self.num_ctx else None


class StepRunState(BaseModel):
    """Execution state of one step (or one loop-iteration sub-step)."""

    path: str
    step_id: str
    step_type: str
    name: str | None = None
    status: StepRunStatus = StepRunStatus.PENDING
    job_id: str | None = Field(
        default=None,
        description="Job id of this attempt; for agent steps the job can be "
        "streamed via /jobs/{job_id}/stream while it runs.",
    )
    session_id: str | None = Field(
        default=None, description="Session the step's job ran in"
    )
    model: str | None = Field(
        default=None, description="Agent steps: model of the agent (cloud models end in '-cloud')"
    )
    telemetry: StepTelemetry | None = Field(
        default=None, description="Agent steps: tokens, context and time of the last attempt"
    )
    inputs: dict[str, Any] | None = Field(
        default=None, description="Resolved inputs of the last attempt"
    )
    result: Any = None
    error: str | None = None
    request: dict[str, Any] | None = Field(
        default=None,
        description="HITL steps: what the reviewer sees, rendered when the step "
        "was reached: {'message': str, 'show': Any, 'form': [FormField dicts]}",
    )
    attempt: int = 0
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @property
    def duration(self) -> float | None:
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None


class FlowRunState(BaseModel):
    """Complete state of a flow run. Persisted as JSON in the project DB and
    sent as snapshot to every new stream subscriber."""

    execution_id: str
    flow_id: str
    session_id: str
    status: FlowRunStatus = FlowRunStatus.RUNNING
    inputs: dict[str, Any] = Field(default_factory=dict)
    top_level_steps: list[str] = Field(
        default_factory=list,
        description="Ids of the flow's top-level steps at run start (order)",
    )
    current_index: int = Field(
        default=0, description="Index of the next top-level step to execute"
    )
    flow_version: str = Field(
        default="",
        description="Fingerprint of what the run executes (steps, inputs, scripts, output) at its "
        "start or last restart; resuming and answering a review check it",
    )
    results: dict[str, Any] = Field(
        default_factory=dict,
        description="Top-level step id -> result; what `{{ steps.<id> }}` sees",
    )
    steps: dict[str, StepRunState] = Field(
        default_factory=dict, description="Step path -> state, in execution order"
    )
    auto_pause_after_step: bool = False
    notify_session_id: str | None = Field(
        default=None,
        description="The chat session that started the run; it gets a note when the run stops",
    )
    error: str | None = None
    output: Any = Field(default=None, description="The flow's result, set when the run completes")
    chain: list[str] = Field(
        default_factory=list, description="Flows whose end started this run, oldest first ('after' triggers)"
    )
    output_from: str | None = Field(
        default=None, description="Where the output comes from: a step id or the flow's output expression"
    )
    output_error: str | None = Field(
        default=None, description="The flow's output expression could not be evaluated"
    )
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @property
    def total_steps(self) -> int:
        return len(self.top_level_steps)

    def default_output_step(self) -> str | None:
        """The last top-level step with a result, not counting review steps:
        their result is the decision, not what the flow produced. A
        condition step counts; its result is that of the branch that ran."""
        for step_id in reversed(self.top_level_steps):
            state = self.steps.get(step_id)
            if state is None or state.step_type == "hitl":
                continue
            if self.results.get(step_id) is not None:
                return step_id
        return None

    def purge_from(self, index: int) -> None:
        """Forgets results and step states of top-level steps >= index
        (including their nested loop steps) so they can run again."""
        self.output = self.output_from = self.output_error = None
        for step_id in self.top_level_steps[index:]:
            self.results.pop(step_id, None)
            for path in [
                p for p in self.steps
                if p == step_id or p.startswith(f"{step_id}[") or p.startswith(f"{step_id}.")
            ]:
                del self.steps[path]
        self.current_index = index


class FlowRunSummary(BaseModel):
    """Compact listing entry for runs of a flow."""

    execution_id: str
    flow_id: str
    session_id: str
    status: FlowRunStatus
    current_index: int
    total_steps: int
    error: str | None = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Requests / responses
# ---------------------------------------------------------------------------


class FlowRunRequest(BaseModel):
    session_id: str | None = Field(
        default=None, description="Session to run the flow in (generated if empty)"
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("inputs", "initial_inputs"),
    )
    auto_pause_after_step: bool = False
    notify_session_id: str | None = Field(
        default=None,
        description="A chat session that gets a note when the run stops (a run an agent started)",
    )
    skip_checks: bool = Field(
        default=False,
        description="Start even if the consistency check reports errors",
    )
    chain: list[str] = Field(
        default_factory=list,
        description="Flows whose end started this run, oldest first ('after' triggers; guards against loops)",
    )


class FlowRestartRequest(BaseModel):
    """Restart from a top-level step, addressed by id or index."""

    step_id: str | None = None
    step_index: int | None = None


class FlowInputRequest(BaseModel):
    """Answer for a step that awaits input; the run continues afterwards."""

    path: str = Field(..., description="Path of the awaiting step")
    values: dict[str, Any] = Field(default_factory=dict)


class FlowRunResponse(BaseModel):
    execution_id: str
    flow_id: str
    session_id: str
    status: FlowRunStatus


class RunRecordResponse(BaseModel):
    """The run record: what happened in a run, as Markdown, and where it was saved."""

    execution_id: str
    markdown: str
    path: str = Field(description="The file in the run's work folder, relative to the workbench")


# ---------------------------------------------------------------------------
# Stream events (SSE)
# ---------------------------------------------------------------------------


class FlowSnapshotEvent(BaseModel):
    """Always the first event of a stream: the full run state, so a client
    can attach to a run at any point."""

    type: Literal["snapshot"] = "snapshot"
    run: FlowRunState


class FlowRunStatusEvent(BaseModel):
    type: Literal["run_status"] = "run_status"
    status: FlowRunStatus
    current_index: int
    error: str | None = None
    # The flow's result, set when the run completes (see FlowRunState.output)
    output: Any = None
    output_from: str | None = None
    output_error: str | None = None


class FlowStepEvent(BaseModel):
    """A step changed state. Carries the complete StepRunState (idempotent,
    clients simply replace their copy by path)."""

    type: Literal["step"] = "step"
    step: StepRunState


class FlowStopEvent(BaseModel):
    """The run's worker stopped (completed, paused, failed or cancelled).
    The stream ends after this event; clients re-subscribe after resume."""

    type: Literal["stop"] = "stop"
    status: FlowRunStatus
    error: str | None = None


FlowStreamEvent = Annotated[
    FlowSnapshotEvent | FlowRunStatusEvent | FlowStepEvent | FlowStopEvent,
    Field(discriminator="type"),
]

FlowStreamEventAdapter: TypeAdapter[FlowStreamEvent] = TypeAdapter(FlowStreamEvent)
