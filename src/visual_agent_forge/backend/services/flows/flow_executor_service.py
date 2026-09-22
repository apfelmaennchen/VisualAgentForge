"""
Visual Agent Forge - Flow Executor Service
==========================================
Executes Flow objects step by step, resolving dynamic inputs, handling job tracking,
and dispatching step types via NodeDispatcher.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    generate_job_id,
)
from visual_agent_forge.backend.schemas.flows import FlowConfig, StepType
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.flow_loader_service import (
    FlowLoaderService,
)
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.script_execution_service import (
    ScriptExecService,
    ScriptExecutionException,
)
from visual_agent_forge.backend.services.flows.step_handlers import (
    AgentStepHandler,
    BaseStepHandler,
    FlowExecutionContext,
    NodeDispatcher,
    ScriptStepHandler,
)
from visual_agent_forge.backend.services.flows.step_handlers.loop_handler import LoopStepHandler


class FlowExecutorError(Exception):
    """Base exception for Flow execution errors."""


class JobCancelledException(Exception):
    """Raised when an underlying execution worker job is cancelled."""

    def __init__(self, job_id: str, message: str = "Job was cancelled.") -> None:
        super().__init__(message)
        self.job_id = job_id


StepCallback = Callable[[str, int, int, Any, str, str | None], None]


@dataclass
class FlowExecutionTracker:
    """Tracks step results, execution status, and job ID mappings during flow lifecycle."""

    session_id: str
    execution_id: str = field(default_factory=lambda: str(uuid4()))
    flow_id: str | None = None
    initial_inputs: dict[str, Any] = field(default_factory=dict)
    step_results: dict[str, Any] = field(default_factory=dict)
    step_job_ids: dict[str, str] = field(default_factory=dict)
    current_step_index: int = 0
    is_paused: bool = False
    is_completed: bool = False


class FlowExecutorService:
    """
    Orchestrates sequential Flow execution using modular step handlers.
    Delegates step resolution and routing to NodeDispatcher.
    """

    def __init__(
        self,
        flow_loader: FlowLoaderService | None = None,
        input_resolver: InputResolverService | None = None,
        script_exec_service: ScriptExecService | None = None,
        dispatcher: NodeDispatcher | None = None,
    ) -> None:
        self.flow_loader = flow_loader or FlowLoaderService()
        self.input_resolver = input_resolver or InputResolverService()
        self.script_exec_service = script_exec_service or ScriptExecService()
        self.sandboxed_jinja_env = SandboxedEnvironment()

        # Setup dispatcher and default step handlers
        self.dispatcher = dispatcher or NodeDispatcher()
        self._register_default_handlers()

    def _register_default_handlers(self) -> None:
        """Registers built-in step handlers for AGENT and SCRIPT node types."""
        self.dispatcher.register_handler(
            StepType.AGENT,
            AgentStepHandler(),
        )
        self.dispatcher.register_handler(
            StepType.SCRIPT,
            ScriptStepHandler(script_exec_service=self.script_exec_service),
        )
        self.dispatcher.register_handler(
            StepType.LOOP,
            LoopStepHandler(
                dispatcher=self.dispatcher,
                input_resolver=self.input_resolver,
            ),
        )

    def register_custom_handler(
        self, step_type: StepType, handler: BaseStepHandler
    ) -> None:
        """Allows registering or overriding step handlers."""
        self.dispatcher.register_handler(step_type, handler)

    def create_tracker(self, flow: FlowConfig, session_id: str) -> FlowExecutionTracker:
        """
        Initializes execution tracker and pre-generates UUIDs for all steps.
        """
        tracker = FlowExecutionTracker(session_id=session_id)
        for step in flow.steps:
            tracker.step_job_ids[step.id] = generate_job_id()
        return tracker

    async def execute_flow_until_pause(
        self,
        tracker: FlowExecutionTracker,
        flow_config: FlowConfig,
        project: ProjectContext,
        project_dir: Path,
        initial_inputs: dict[str, Any] | None = None,
        db_session: Session | None = None,
        step_callback: StepCallback | None = None,
        auto_pause_after_step: bool = False,
    ) -> FlowExecutionTracker:
        """
        Executes flow steps sequentially starting from tracker.current_step_index.
        Pauses gracefully instead of crashing on script/execution errors.
        """
        tracker.is_paused = False
        steps = flow_config.steps
        total_steps = len(steps)

        # Build state context shared across handlers
        context = FlowExecutionContext(
            tracker=tracker,
            flow_config=flow_config,
            project=project,
            project_dir=project_dir,
            db_session=db_session,
            step_callback=step_callback,
            auto_pause_after_step=auto_pause_after_step,
        )

        while tracker.current_step_index < total_steps:
            step = steps[tracker.current_step_index]
            job_id = tracker.step_job_ids[step.id]

            # 1. Resolve dynamic inputs via InputResolverService
            try:
                resolved_inputs = self.input_resolver.resolve_step_inputs(
                    step=step,
                    step_results=tracker.step_results,
                    initial_inputs=initial_inputs,
                )
            except Exception as exc:
                logger.error(
                    f"Failed to resolve inputs for step '{step.id}': {exc}",
                    exc_info=True,
                )
                context.notify_step_update(
                    step.id,
                    tracker.current_step_index,
                    total_steps,
                    None,
                    "paused",
                    job_id,
                )
                tracker.is_paused = True
                return tracker

            # 2. Notify execution start
            context.notify_step_update(
                step.id,
                tracker.current_step_index,
                total_steps,
                None,
                "running",
                job_id,
            )

            # 3. Dispatch step execution to the registered step handler
            try:
                step_result = await self.dispatcher.dispatch(
                    step=step,
                    step_index=tracker.current_step_index,
                    context=context,
                    resolved_inputs=resolved_inputs,
                )
            except JobCancelledException:
                logger.info(f"Job '{step.id}' (Job {job_id}) was cancelled.")
                context.notify_step_update(
                    step.id,
                    tracker.current_step_index,
                    total_steps,
                    None,
                    "cancelled",
                    job_id,
                )
                raise
            except (FileNotFoundError, ScriptExecutionException, Exception) as exc:
                # Gracefully pause flow session instead of raising an unhandled exception
                logger.warning(
                    f"Step '{step.id}' encountered a recoverable error: {exc}. Pausing flow session.",
                    exc_info=True,
                )
                context.notify_step_update(
                    step.id,
                    tracker.current_step_index,
                    total_steps,
                    str(exc),
                    "paused",
                    job_id,
                )
                tracker.is_paused = True
                # current_step_index is intentionally left un-incremented so resuming retries this step
                return tracker

            # 4. Record output & update state
            tracker.step_results[step.id] = step_result
            context.notify_step_update(
                step.id,
                tracker.current_step_index,
                total_steps,
                step_result,
                "completed",
                job_id,
            )

            tracker.current_step_index += 1

            # 5. Check auto-pause flag (e.g., UI step-by-step debug mode)
            if auto_pause_after_step and tracker.current_step_index < total_steps:
                tracker.is_paused = True
                logger.info(
                    f"Flow execution paused after step '{step.id}' due to auto_pause flag."
                )
                break

        if tracker.current_step_index >= total_steps:
            tracker.is_completed = True
            logger.info(
                f"Flow execution completed successfully for session '{tracker.session_id}'."
            )

        return tracker