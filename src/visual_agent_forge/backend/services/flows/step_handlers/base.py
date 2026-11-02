"""
Visual Agent Forge - Base Step Handler & Execution Context
==========================================================
Provides the execution context shared by all step handlers and the abstract
base class for modular flow step handlers.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Protocol

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState
from visual_agent_forge.schemas.flows import FlowConfig, FlowStep


class FlowRunListener(Protocol):
    """Receives run/step state changes (e.g. to broadcast and persist them)."""

    async def on_step(self, run: FlowRunState, step: StepRunState) -> None: ...

    async def on_run(self, run: FlowRunState) -> None: ...


def _never() -> bool:
    return False


@dataclass
class FlowExecutionContext:
    """
    Execution context passed to step handlers.

    Holds the run state, the project, and the *scope* a step executes in:
    top-level steps see the run's results/inputs, loop iterations get a child
    context with their own path prefix, session and variable scope.
    """

    run: FlowRunState
    flow_config: FlowConfig
    project: ProjectContext
    project_dir: Path
    listener: FlowRunListener | None = None
    session_id: str = ""
    path_prefix: str = ""
    # step id -> result, visible as `{{ steps.<id> }}` inside this scope
    scope_results: dict[str, Any] = field(default_factory=dict)
    # variables visible as `{{ inputs.<name> }}` and `{{ <name> }}`
    scope_inputs: dict[str, Any] = field(default_factory=dict)
    # Ids of the flows this scope runs in (sub-flows): the recursion check
    flow_stack: tuple[str, ...] = ()
    # Asked before every step, nested ones too: a loop of agent calls
    # stops at its next step, not after the whole loop
    pause_requested: Callable[[], bool] = _never

    def __post_init__(self) -> None:
        if not self.session_id:
            self.session_id = self.run.session_id

    def path_for(self, step_id: str) -> str:
        return f"{self.path_prefix}.{step_id}" if self.path_prefix else step_id

    def step_state(self, step: FlowStep) -> StepRunState:
        """State of the step's current attempt (created by the step runner)."""
        return self.run.steps[self.path_for(step.id)]

    def child(
        self,
        *,
        path_prefix: str,
        session_id: str,
        scope_results: dict[str, Any],
        scope_inputs: dict[str, Any],
    ) -> FlowExecutionContext:
        return replace(
            self,
            path_prefix=path_prefix,
            session_id=session_id,
            scope_results=scope_results,
            scope_inputs=scope_inputs,
        )

    async def notify_step(self, step: StepRunState) -> None:
        if self.listener:
            await self.listener.on_step(self.run, step)

    async def notify_run(self) -> None:
        if self.listener:
            await self.listener.on_run(self.run)


class BaseStepHandler(ABC):
    """Abstract base class for step execution strategies."""

    @abstractmethod
    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        """
        Executes a single step instance.

        The step's StepRunState (context.step_state(step)) already exists and
        carries the job id to use for this attempt.

        Returns:
            The output/result object of the step execution.
        """
