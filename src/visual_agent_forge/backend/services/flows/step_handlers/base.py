"""
Visual Agent Forge - Base Step Handler & Execution Context
==========================================================
Provides the base execution context data wrapper and abstract base class
for modular flow step handlers.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING
from sqlalchemy.orm import Session

from visual_agent_forge.backend.schemas.flows import FlowConfig, FlowStep
from visual_agent_forge.backend.schemas.project import ProjectContext

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.flow_executor_service import (
        FlowExecutionTracker,
    )


StepCallback = Callable[[str, int, int, Any, str, str | None], None]


@dataclass
class FlowExecutionContext:
    """
    Shared execution context passed across handlers during flow execution.
    Contains project workspace references, active tracking, database session,
    and callback triggers.
    """

    tracker: FlowExecutionTracker
    flow_config: FlowConfig
    project: ProjectContext
    project_dir: Path
    db_session: Session | None = None
    step_callback: StepCallback | None = None
    auto_pause_after_step: bool = False

    def notify_step_update(
        self,
        step_key: str,
        index: int,
        total: int,
        result: Any,
        status: str,
        job_id: str | None = None,
    ) -> None:
        """Helper to invoke step update callback safely if registered."""
        if self.step_callback:
            self.step_callback(step_key, index, total, result, status, job_id)


class BaseStepHandler(ABC):
    """Abstract Base Class for step execution strategies."""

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

        Returns:
            The output/result object of the step execution.
        """
        pass