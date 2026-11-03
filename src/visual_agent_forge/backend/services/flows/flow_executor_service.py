"""
Visual Agent Forge - Flow Executor Service
==========================================
Executes a flow run step by step from its current position: resolves inputs,
dispatches each step to its handler (via the step runner) and keeps the
FlowRunState up to date. The executor knows nothing about HTTP, SSE or
persistence; those are attached through a FlowRunListener.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.flow_loader_service import (
    FlowLoaderService,
)
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.step_handlers import (
    AgentStepHandler,
    BaseStepHandler,
    FlowExecutionContext,
    FlowRunListener,
    NodeDispatcher,
    ScriptStepHandler,
)
from visual_agent_forge.backend.services.flows.step_handlers.condition_handler import (
    ConditionStepHandler,
)
from visual_agent_forge.backend.services.flows.step_handlers.flow_handler import FlowStepHandler
from visual_agent_forge.backend.services.flows.step_handlers.decision_handler import DecisionStepHandler
from visual_agent_forge.backend.services.flows.step_handlers.tool_handler import ToolStepHandler
from visual_agent_forge.backend.services.flows.step_handlers.hitl_handler import (
    HitlStepHandler,
)
from visual_agent_forge.backend.services.flows.step_handlers.loop_handler import (
    LoopStepHandler,
)
from visual_agent_forge.backend.services.flows.step_handlers.step_runner import (
    AwaitingInputError,
    FlowPausedError,
    StepFailedError,
    run_step,
)
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, utc_now
from visual_agent_forge.schemas.flows import FlowConfig, StepType


class FlowExecutorError(Exception):
    """Base exception for Flow execution errors."""


class FlowExecutorService:
    """
    Orchestrates sequential flow execution using modular step handlers.
    Delegates step routing to NodeDispatcher.
    """

    def __init__(
        self,
        flow_loader: FlowLoaderService | None = None,
        input_resolver: InputResolverService | None = None,
        dispatcher: NodeDispatcher | None = None,
    ) -> None:
        self.flow_loader = flow_loader or FlowLoaderService()
        self.input_resolver = input_resolver or InputResolverService()

        self.dispatcher = dispatcher or NodeDispatcher()
        self._register_default_handlers()

    def _register_default_handlers(self) -> None:
        """Registers the built-in step handlers."""
        self.dispatcher.register_handler(StepType.AGENT, AgentStepHandler())
        self.dispatcher.register_handler(
            StepType.SCRIPT,
            ScriptStepHandler(),
        )
        self.dispatcher.register_handler(
            StepType.LOOP,
            LoopStepHandler(
                dispatcher=self.dispatcher,
                input_resolver=self.input_resolver,
            ),
        )
        self.dispatcher.register_handler(
            StepType.CONDITION,
            ConditionStepHandler(
                dispatcher=self.dispatcher,
                input_resolver=self.input_resolver,
            ),
        )
        self.dispatcher.register_handler(
            StepType.HITL, HitlStepHandler(input_resolver=self.input_resolver)
        )
        self.dispatcher.register_handler(StepType.TOOL, ToolStepHandler())
        self.dispatcher.register_handler(
            StepType.DECISION, DecisionStepHandler(input_resolver=self.input_resolver)
        )
        self.dispatcher.register_handler(
            StepType.FLOW,
            FlowStepHandler(
                dispatcher=self.dispatcher,
                input_resolver=self.input_resolver,
                flow_loader=self.flow_loader,
            ),
        )

    def register_custom_handler(
        self, step_type: StepType, handler: BaseStepHandler
    ) -> None:
        """Allows registering or overriding step handlers."""
        self.dispatcher.register_handler(step_type, handler)

    async def execute(
        self,
        run: FlowRunState,
        flow_config: FlowConfig,
        project: ProjectContext,
        listener: FlowRunListener | None = None,
        pause_requested: Callable[[], bool] = lambda: False,
    ) -> FlowRunState:
        """Runs top-level steps from run.current_index until the flow is
        completed, paused, failed or cancelled.

        - A failing step sets the run to FAILED; current_index stays on that
          step, so resuming retries it.
        - A HITL step sets the run to AWAITING_INPUT and returns; after the
          answer is stored, execute() is called again and continues there.
        - pause_requested() takes effect before the next step at any depth
          (inside a loop or a sub-flow too); auto_pause_after_step between
          top-level steps.
        - Cancellation (asyncio.CancelledError, e.g. from task.cancel()) marks
          the running step and the run as CANCELLED and is re-raised.
        """
        steps = flow_config.steps
        run.top_level_steps = [step.id for step in steps]

        context = FlowExecutionContext(
            run=run,
            flow_config=flow_config,
            project=project,
            project_dir=Path(project.path),
            listener=listener,
            session_id=run.session_id,
            pause_requested=pause_requested,
            # Same dict objects: top-level results land directly in the run.
            scope_results=run.results,
            scope_inputs=run.inputs,
        )

        await self._set_status(context, FlowRunStatus.RUNNING)

        try:
            while run.current_index < len(steps):
                step = steps[run.current_index]
                await run_step(
                    self.dispatcher,
                    self.input_resolver,
                    step,
                    run.current_index,
                    context,
                )
                run.current_index += 1

                has_more = run.current_index < len(steps)
                if has_more and (run.auto_pause_after_step or pause_requested()):
                    logger.info(
                        f"Flow run '{run.execution_id}' paused after step '{step.id}'."
                    )
                    await self._set_status(context, FlowRunStatus.PAUSED)
                    return run

        except asyncio.CancelledError:
            logger.info(f"Flow run '{run.execution_id}' cancelled.")
            await self._set_status(context, FlowRunStatus.CANCELLED)
            raise

        except AwaitingInputError as exc:
            logger.info(f"Flow run '{run.execution_id}' awaits input at '{exc.path}'.")
            await self._set_status(context, FlowRunStatus.AWAITING_INPUT)
            return run

        except FlowPausedError as exc:
            logger.info(f"Flow run '{run.execution_id}' paused before '{exc.path}'.")
            await self._set_status(context, FlowRunStatus.PAUSED)
            return run

        except StepFailedError as exc:
            # A failing step is an expected outcome (bad input, script error,
            # model error); the traceback is only useful when debugging.
            logger.warning(f"Flow run '{run.execution_id}': {exc}")
            logger.debug("Step failure details", exc_info=exc.cause)
            await self._set_status(context, FlowRunStatus.FAILED, error=str(exc))
            return run

        except Exception as exc:  # defensive: errors outside of step execution
            logger.error(
                f"Flow run '{run.execution_id}' crashed: {exc}", exc_info=True
            )
            await self._set_status(context, FlowRunStatus.FAILED, error=str(exc))
            return run

        self._set_output(run, flow_config)
        logger.info(f"Flow run '{run.execution_id}' completed.")
        await self._set_status(context, FlowRunStatus.COMPLETED)
        return run

    def _set_output(self, run: FlowRunState, flow_config: FlowConfig) -> None:
        """The flow's result: its declared `output` (a step id or an
        expression on the results), else the default step's result. An
        output that cannot be evaluated does not fail the finished run; it
        is reported in output_error."""
        run.output = run.output_from = run.output_error = None
        declared = (flow_config.output or "").strip()
        if not declared:
            step_id = run.default_output_step()
            if step_id is not None:
                run.output, run.output_from = run.results.get(step_id), step_id
            return
        if declared in run.results:
            run.output, run.output_from = run.results[declared], declared
            return
        context = self.input_resolver.build_context(run.results, run.inputs)
        try:
            run.output = self.input_resolver.resolve_value(
                declared if "{{" in declared else f"{{{{ {declared} }}}}", context, "output"
            )
            run.output_from = declared
        except Exception as exc:
            run.output_error = str(exc)
            logger.warning(f"Flow run '{run.execution_id}': output not available: {exc}")

    @staticmethod
    async def _set_status(
        context: FlowExecutionContext,
        status: FlowRunStatus,
        error: str | None = None,
    ) -> None:
        context.run.status = status
        context.run.error = error
        context.run.updated_at = utc_now()
        await context.notify_run()
