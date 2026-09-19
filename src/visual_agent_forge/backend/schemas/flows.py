"""
Visual Agent Forge - Flow Schemas
==================================
Data models for flows, steps, execution requests, and status handles.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


class StepType(str, Enum):
    AGENT = "agent"
    SCRIPT = "script"
    CONDITION = "condition"
    LOOP = "loop"


class FlowExecutionStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


# --- Control Responses ---

class FlowStatusResponse(BaseModel):
    execution_id: str
    flow_id: str
    session_id: str
    status: FlowExecutionStatus
    current_step_index: int
    total_steps: int
    current_step_id: Optional[str] = None
    inputs: Dict[str, Any] = Field(default_factory=dict)
    outputs: Dict[str, Any] = Field(default_factory=dict)
    step_jobs: Dict[str, str] = Field(
        default_factory=dict,
        description="Mapping of step keys to generated job execution IDs",
    )
    error: Optional[str] = None


class FlowStep(BaseModel):
    id: str = Field(
        ...,
        description="Unique identifier for the step within the flow DAG"
    )
    name: Optional[str] = Field(
        default=None,
        description="Optional display label for UI logging (e.g. 'Extract Project Metadata')"
    )
    type: StepType = Field(
        ...,
        description="Mandatory discriminator for step execution type"
    )

    # --- Agent Step Requirements ---
    agent_id: Optional[str] = Field(
        default=None,
        description="Target AGENT.md profile ID (required for 'agent' steps)"
    )
    task_id: Optional[str] = Field(
        default=None,
        description="Target TASK.md template ID (required for 'agent' steps)"
    )

    # --- Script Step Requirements ---
    script: Optional[str] = Field(
        default=None,
        description="Identifier for external script or inline python block (required for 'script' steps)"
    )

    # --- Control Flow Requirements (Condition / Loop) ---
    condition_expr: Optional[str] = Field(
        default=None,
        description="Jinja2 or Python expression evaluating to bool (required for 'condition' steps)"
    )
    loop_over: Optional[str] = Field(
        default=None,
        description="Iterable expression from state context (required for 'loop' steps)"
    )

    # --- Input Mapping & Storage ---
    inputs: Dict[str, Any] = Field(
        default_factory=dict,
        description="Unified input parameters passed to node execution"
    )

    @model_validator(mode="before")
    @classmethod
    def consolidate_inputs(cls, data: Any) -> Any:
        """Normalizes 'input_mapping' or 'task_inputs' into the primary 'inputs' field before validation."""
        if isinstance(data, dict):
            unified_inputs = {}
            # Merge in order of priority: inputs -> input_mapping -> task_inputs
            for key in ("task_inputs", "input_mapping", "inputs"):
                if key in data and isinstance(data[key], dict):
                    unified_inputs.update(data[key])
            data["inputs"] = unified_inputs
        return data

    @model_validator(mode="after")
    def validate_step_type_contracts(self) -> "FlowStep":
        """Enforces mandatory field contracts based on the step type."""
        if self.type == StepType.AGENT:
            missing = []
            if not self.agent_id:
                missing.append("agent_id")
            if not self.task_id:
                missing.append("task_id")
            if missing:
                raise ValueError(
                    f"Agent step '{self.id}' requires: {', '.join(missing)}."
                )

        elif self.type == StepType.SCRIPT:
            if not self.script:
                raise ValueError(
                    f"Script step '{self.id}' requires 'script'."
                )

        elif self.type == StepType.CONDITION:
            if not self.condition_expr:
                raise ValueError(
                    f"Condition step '{self.id}' requires 'condition_expr'."
                )

        elif self.type == StepType.LOOP:
            if not self.loop_over:
                raise ValueError(
                    f"Loop step '{self.id}' requires 'loop_over'."
                )

        return self


class FlowConfig(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    steps: List[FlowStep]
    inline_scripts: Dict[str, str] = Field(
        default_factory=dict,
        description="Extracted Python scripts from the flow Markdown body",
    )
    documentation: Optional[str] = Field(
        default="", description="Der Markdown-Body der FLOW.md zur Dokumentation"
    )


class FlowInfo(BaseModel):
    id: str
    name: str
    file_name: str
    file_path: str
    config: FlowConfig


class FlowExecutionRequest(BaseModel):
    session_id: str
    initial_inputs: Dict[str, Any] = Field(default_factory=dict)


class FlowExecutionResponse(BaseModel):
    flow_id: str
    session_id: str
    execution_id: str
    status: FlowExecutionStatus
    outputs: Dict[str, Any] = Field(default_factory=dict)
    step_jobs: Dict[str, str] = Field(default_factory=dict)


class FlowStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"
