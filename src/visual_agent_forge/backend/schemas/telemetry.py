from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TurnTelemetry(BaseModel):
    """Pydantic model representing execution telemetry for a single turn."""

    # Context & Tracing Metadata
    job_id: str | None = Field(
        default=None, description="Unique ID of the executing AgentJob"
    )
    agent_id: str | None = Field(
        default=None, description="ID of the executing agent"
    )
    task_id: str | None = Field(
        default=None, description="ID of the executed task template"
    )
    flow_id: str | None = Field(
        default=None, description="ID of the parent flow if executed within DAG"
    )
    flow_exec_id: str | None = Field(
        default=None, description="ID of the flow execution"
    )
    model: str | None = Field(
        default=None, description="Name of the LLM model used"
    )
    project_slug: str | None = Field(
        default=None, description="Slug of the current project"
    )

    # Runtime Execution Status & Metrics
    status: str = Field(
        default="completed",
        description="Execution status: completed, failed, cancelled",
    )
    token_usage: dict[str, int] = Field(
        default_factory=dict,
        description="Token breakdown (prompt, completion, total)",
    )
    latency_ms: float | None = Field(
        default=None, description="Turn duration in milliseconds"
    )
    metrics: dict[str, Any] = Field(
        default_factory=dict, description="Additional agent runtime metrics"
    )