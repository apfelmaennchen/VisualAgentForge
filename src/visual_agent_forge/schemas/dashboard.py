"""
Visual Agent Forge - Dashboard Schemas
======================================
Contract of GET /api/v1/dashboard: what is running, what ran, what waits for
a person and what it cost, for one project. Shared by the backend endpoint
and the frontend DashboardClient (pydantic + stdlib only).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from visual_agent_forge.schemas.triggers import TriggerInfo

# Flow runs and chat jobs use different words for the same states; the
# dashboard shows one set: running, paused, awaiting_input, completed,
# failed, cancelled.
ActivityStatus = Literal["queued", "running", "paused", "awaiting_input", "completed", "failed", "cancelled"]

JOB_STATUS_MAP: dict[str, ActivityStatus] = {
    "started": "running",
    "completed": "completed",
    "error": "failed",
    "cancelled": "cancelled",
}


class ActivityItem(BaseModel):
    """One flow run or one chat job."""

    kind: Literal["flow_run", "chat_job"]
    id: str = Field(..., description="Execution id of the run or id of the job")
    title: str = Field(..., description="Flow id or agent id")
    session_id: str
    status: ActivityStatus
    started_at: datetime
    finished_at: datetime | None = Field(
        default=None, description="Last update of a run or job that is no longer running"
    )
    progress: str | None = Field(default=None, description="Flow runs: 'step 2 of 5'")
    error: str | None = None


class WaitingItem(BaseModel):
    """Something only a person can continue: a review step or a tool approval."""

    kind: Literal["review", "approval"]
    title: str = Field(..., description="Flow id or agent id")
    detail: str = Field(..., description="The review step or the tool waiting for approval")
    arguments: str | None = Field(default=None, description="Approvals: the tool's arguments, shortened")
    session_id: str
    execution_id: str | None = Field(default=None, description="Set when it belongs to a flow run")
    flow_id: str | None = None
    job_id: str | None = None
    approval_id: str | None = None
    since: datetime | None = None


class UsageRow(BaseModel):
    """Model usage of one agent with one model, from the stored turn telemetry."""

    agent_id: str
    model: str
    turns: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    wall_seconds: float = 0.0

    @property
    def avg_seconds(self) -> float:
        return self.wall_seconds / self.turns if self.turns else 0.0


class DashboardCounts(BaseModel):
    running: int = 0
    queued: int = Field(default=0, description="Chat jobs waiting for a free place (VAF_MAX_PARALLEL_JOBS)")
    waiting: int = 0
    failed: int = 0
    completed: int = 0


class DashboardResponse(BaseModel):
    days: int = Field(..., description="Time window of activity, counts and usage")
    counts: DashboardCounts
    waiting: list[WaitingItem] = Field(default_factory=list)
    activity: list[ActivityItem] = Field(default_factory=list, description="Newest first")
    usage: list[UsageRow] = Field(default_factory=list, description="Most turns first")
    triggers: list[TriggerInfo] = Field(
        default_factory=list, description="The switched-on triggers of all flows, the next to fire first"
    )
    triggers_off: int = Field(default=0, description="How many triggers of the flows are switched off")


# ---------------------------------------------------------------------------
# GET /api/v1/dashboard/system: shown next to the dashboard
# ---------------------------------------------------------------------------


class ModelStatus(BaseModel):
    role: str = Field(..., description="chat, embeddings or vision")
    name: str
    required: bool
    purpose: str
    installed: bool


class OllamaStatus(BaseModel):
    url: str
    reachable: bool
    error: str | None = None
    version: str | None = Field(default=None, description="Ollama's version (behind the VAF Router: its Ollama's)")
    models: list[ModelStatus] = Field(default_factory=list)


class RouterServer(BaseModel):
    """A server with a url in the router's file."""
    name: str
    kind: str
    url: str
    model: str = ""


class RouterLocal(BaseModel):
    """A local Gufo or FastFlowLM the router starts on demand."""
    version: str | None = Field(default=None, description="None: not known (image not pulled, flm silent)")
    url: str
    models: list[str] = Field(default_factory=list)
    running: str | bool | None = Field(default=None, description="Gufo: the model running; FastFlowLM: whether it runs")
    context: int | None = None
    stops_in: int | None = Field(default=None, description="Seconds until the idle stop")


class RouterStatus(BaseModel):
    """GET /vaf-router/status of the VAF Router, when VAF talks to one."""
    listen: str
    file: str
    ollama: str
    gufo: RouterLocal | None = None
    flm: RouterLocal | None = None
    servers: list[RouterServer] = Field(default_factory=list)


class ProjectStats(BaseModel):
    name: str
    slug: str
    path: str
    agents: int = 0
    tasks: int = 0
    flows: int = 0
    skills: int = Field(default=0, description="The project's own skills")
    builtin_skills: int = 0
    knowledge_files: int = Field(default=0, description="Files in the knowledge folder")
    indexed_files: int = Field(default=0, description="Files in the search index")
    chunks: int = 0
    sessions: int = Field(default=0, description="Chat and flow sessions (without sub-sessions)")
    db_bytes: int = 0
    workbench_bytes: int = Field(default=0, description="Work files of all sessions")


class SystemInfo(BaseModel):
    version: str
    vaf_dir: str
    ollama: OllamaStatus
    router: RouterStatus | None = Field(default=None, description="None: VAF talks to Ollama directly")
    project: ProjectStats


# ---------------------------------------------------------------------------
# POST /api/v1/dashboard/cleanup: tidy the run history
# ---------------------------------------------------------------------------


class CleanupRequest(BaseModel):
    """Removes entries from the run history. Running runs and jobs are never
    touched; chat histories, work files and the model usage stay."""

    older_than_days: int = Field(default=0, ge=0, description="0: any age; else by last update")
    flow_runs: bool = Field(default=True, description="Completed, failed and cancelled flow runs")
    chat_jobs: bool = Field(default=True, description="Completed, failed and cancelled chat jobs")
    waiting_runs: bool = Field(
        default=False, description="Also runs waiting at a review step or paused (cannot be continued then)"
    )


class CleanupResponse(BaseModel):
    flow_runs: int = 0
    chat_jobs: int = 0


class LogEntry(BaseModel):
    time: str
    level: str
    source: str = Field(default="", description="file:line of the log call")
    message: str


class LogResponse(BaseModel):
    """GET /api/v1/dashboard/log: the newest entries of the VAF log file."""

    path: str
    entries: list[LogEntry] = Field(default_factory=list)
    size: int = 0


class ProjectEvent(BaseModel):
    """What changed in the project for an open page (GET /dashboard/events):
    a job started in a session (its chat follows it), what waits for a
    person changed (a review, an approval: the badge counts again), or a
    trigger fired or was switched (the dashboard's list)."""

    kind: Literal["job_started", "waiting_changed", "triggers_changed"]
    session_id: str | None = Field(default=None, description="job_started: the session it runs in")
    job_id: str | None = None
    agent_id: str | None = None
