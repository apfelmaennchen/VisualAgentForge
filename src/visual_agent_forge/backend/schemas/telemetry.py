from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class TurnTelemetry(BaseModel):
    """Pydantic model representing execution telemetry for a single turn."""

    project_slug: Optional[str] = Field(default=None, description="Slug of the current project")
    status: str = Field(default="completed", description="Execution status: completed, failed, cancelled")
    token_usage: Dict[str, int] = Field(default_factory=dict, description="Token breakdown (prompt, completion, total)")
    latency_ms: Optional[float] = Field(default=None, description="Turn duration in milliseconds")
    metrics: Dict[str, Any] = Field(default_factory=dict, description="Additional agent runtime metrics")