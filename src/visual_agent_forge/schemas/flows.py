"""
Visual Agent Forge - Flow Definition Schemas
=============================================
Data models for flow definitions (the YAML frontmatter of flows/*.md).
Shared by the backend (loader/executor) and the frontend (editor
validation); runtime state and stream events live in flow_runs.py.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import AliasChoices, BaseModel, Field, model_validator


class StepType(str, Enum):
    AGENT = "agent"
    SCRIPT = "script"
    CONDITION = "condition"
    LOOP = "loop"
    HITL = "hitl"


class FormFieldType(str, Enum):
    TEXT = "text"
    TEXTAREA = "textarea"
    NUMBER = "number"
    BOOL = "bool"
    CHOICE = "choice"


class FormField(BaseModel):
    """One field of a human-in-the-loop form."""

    name: str = Field(..., description="Key of the value in the step result")
    type: FormFieldType = FormFieldType.TEXT
    label: str | None = Field(default=None, description="Shown above the field (default: name)")
    options: list[str] = Field(
        default_factory=list, description="Choices ('choice' fields only)"
    )
    default: Any = Field(
        default=None,
        description="Pre-filled value; may be a template, e.g. '{{ steps.draft }}' "
        "to let the reviewer edit a draft",
    )
    required: bool = Field(
        default=True, description="Must be filled in ('bool' fields are never empty)"
    )

    @model_validator(mode="after")
    def validate_choice(self) -> FormField:
        if self.type is FormFieldType.CHOICE and not self.options:
            raise ValueError(f"Choice field '{self.name}' requires 'options'.")
        return self


class FlowStep(BaseModel):
    id: str = Field(
        ..., description="Unique identifier for the step within the flow DAG"
    )
    name: str | None = Field(
        default=None,
        description="Optional display label for UI logging (e.g. 'Extract Project Metadata')",
    )
    type: StepType = Field(
        ..., description="Mandatory discriminator for step execution type"
    )

    # --- Agent Step Requirements ---
    agent_id: str | None = Field(
        default=None,
        description="Target AGENT.md profile ID (required for 'agent' steps)",
    )
    task_id: str | None = Field(
        default=None,
        description="Target TASK.md template ID (required for 'agent' steps)",
    )

    # --- Script Step Requirements ---
    script: str | None = Field(
        default=None,
        description="Identifier for external script or inline python block (required for 'script' steps)",
    )
    execution_mode: str = Field(
        default="auto",
        description="Script execution mode: 'auto', 'python' or 'cli'",
    )
    timeout: float | None = Field(
        default=None, description="Script timeout in seconds (default: service default)"
    )

    # --- Control Flow Requirements (Condition / Loop) ---
    condition: str | None = Field(
        default=None,
        validation_alias=AliasChoices("condition", "condition_expr"),
        description="Condition steps: expression on earlier results, e.g. "
        "\"steps.classify.category == 'invoice'\" ({{ }} optional)",
    )
    then_steps: list[FlowStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("then", "then_steps"),
        description="Condition steps: executed if the condition is true (YAML key 'then')",
    )
    else_steps: list[FlowStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("else", "else_steps"),
        description="Condition steps: executed if the condition is false (YAML key 'else')",
    )

    # --- Human-in-the-loop ---
    message: str | None = Field(
        default=None,
        description="HITL steps: text shown to the reviewer (template)",
    )
    show: Any | None = Field(
        default=None,
        description="HITL steps: what to review, e.g. '{{ steps.draft }}'",
    )
    form: list[FormField] | None = Field(
        default=None,
        description="HITL steps: fields the reviewer fills in; the step result is "
        "a dict of their values (no form = just 'Continue')",
    )

    # Loop Target Expressions & Aliases
    loop_over: Any | None = Field(
        default=None,
        description="Iterable expression or list from state context (required for 'loop' steps)",
    )
    over: Any | None = Field(default=None, description="Alias for loop_over")
    items: Any | None = Field(default=None, description="Alias for loop_over")

    # Loop Execution Configurations
    item_var: str = Field(
        default="item",
        description="Variable name assigned to the current iteration item in context",
    )
    concurrency: int = Field(
        default=1,
        ge=1,
        description="Maximum concurrent loop iterations (1 = sequential, >1 = parallel)",
    )
    output_mode: str = Field(
        default="all",
        description="Aggregation strategy for loop step outputs: 'all' or 'last_only'",
    )
    steps: list[FlowStep] | None = Field(
        default=None, description="Nested steps executed per loop iteration"
    )
    flow_ref: str | None = Field(
        default=None,
        description="External flow reference ID to execute per loop iteration",
    )

    # --- Session history ---
    session_history: bool | None = Field(
        default=None,
        description="Agent steps only: let the agent see the session's chat "
        "history (previous steps and runs in the same session). Overrides the "
        "flow's session_history; unset = use the flow setting.",
    )

    # --- Input Mapping & Storage ---
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Unified input parameters passed to node execution",
    )

    @model_validator(mode="before")
    @classmethod
    def consolidate_inputs_and_loop_aliases(cls, data: Any) -> Any:
        """
        Normalizes 'input_mapping' or 'task_inputs' into 'inputs'
        and consolidates 'over' / 'items' aliases into 'loop_over'.
        """
        if isinstance(data, dict):
            # 1. Normalize inputs
            unified_inputs = {}
            for key in ("task_inputs", "input_mapping", "inputs"):
                if key in data and isinstance(data[key], dict):
                    unified_inputs.update(data[key])
            data["inputs"] = unified_inputs

            # 2. Normalize loop iteration targets (over / items -> loop_over)
            if not data.get("loop_over"):
                if data.get("over"):
                    data["loop_over"] = data["over"]
                elif data.get("items"):
                    data["loop_over"] = data["items"]

        return data

    @model_validator(mode="after")
    def validate_step_type_contracts(self) -> FlowStep:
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
                raise ValueError(f"Script step '{self.id}' requires 'script'.")

        elif self.type == StepType.CONDITION:
            if not self.condition:
                raise ValueError(f"Condition step '{self.id}' requires 'condition'.")
            if not self.then_steps and not self.else_steps:
                raise ValueError(
                    f"Condition step '{self.id}' requires 'then' and/or 'else' steps."
                )

        elif self.type == StepType.HITL:
            if not self.message:
                raise ValueError(f"HITL step '{self.id}' requires a 'message'.")
            names = [f.name for f in self.form or []]
            if len(names) != len(set(names)):
                raise ValueError(f"HITL step '{self.id}' has duplicate form field names.")

        elif self.type == StepType.LOOP:
            target = self.loop_over or self.over or self.items
            if target is None:
                raise ValueError(
                    f"Loop step '{self.id}' requires an iteration target ('loop_over', 'over', or 'items')."
                )
            if not self.steps and not self.flow_ref:
                raise ValueError(
                    f"Loop step '{self.id}' requires either nested 'steps' or a 'flow_ref'."
                )

        return self


class FlowConfig(BaseModel):
    id: str
    name: str
    description: str | None = None
    session_history: bool = Field(
        default=False,
        description="If true, agent steps see the chat history of the session "
        "the flow runs in, including earlier runs in the same session. "
        "Default: every agent step runs isolated (only its task prompt).",
    )
    steps: list[FlowStep]
    inline_scripts: dict[str, str] = Field(
        default_factory=dict,
        description="Extracted Python scripts from the flow Markdown body",
    )
    documentation: str | None = Field(
        default="", description="Markdown body of the flow file (documentation)"
    )


class FlowInfo(BaseModel):
    id: str
    name: str
    file_name: str
    file_path: str
    config: FlowConfig


# --- Consistency check (see backend flow_check_service) ---


class FlowProblem(BaseModel):
    """A problem found before running a flow. Errors block a run (they would
    fail at runtime, usually after earlier steps already spent LLM time);
    warnings are hints."""

    severity: str = Field(..., description="'error' or 'warning'")
    message: str
    step_id: str | None = None
    step_path: list[int | str] = Field(
        default_factory=list,
        description="Index path of the step: [1, 0] = steps[1].steps[0] (loop "
        "body), [2, 'then', 0] = first step of the then branch of steps[2]; "
        "empty for flow-level problems",
    )
    field: str | None = Field(default=None, description="e.g. 'inputs.topic'")


class FlowCheckRequest(BaseModel):
    text: str = Field(..., description="Complete flow file (may be unsaved)")
    flow_id: str | None = None
    inputs: dict[str, Any] | None = Field(
        default=None,
        description="Run inputs; when given, referenced flow inputs must be present",
    )


class FlowCheckResponse(BaseModel):
    problems: list[FlowProblem] = Field(default_factory=list)

    @property
    def errors(self) -> list[FlowProblem]:
        return [p for p in self.problems if p.severity == "error"]
