"""
Visual Agent Forge - Loop Step Handler
======================================
Executes nested flow steps in a loop over an iterable target sequence.
Supports sequential or parameter-controlled parallel execution via asyncio.Semaphore.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import asyncio
import json
from typing import TYPE_CHECKING, Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.flows.step_handlers.step_runner import (
    AwaitingInputError,
    FlowPausedError,
    StepFailedError,
    run_step_sequence,
)
from visual_agent_forge.schemas.flows import FlowStep, StepType

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.step_handlers.dispatcher import (
        NodeDispatcher,
    )


class LoopStepHandler(BaseStepHandler):
    """
    Executes a LOOP step over an iterable sequence of items.

    - Each iteration runs the nested 'steps' in a child context:
      path "<loop>[<i>].<sub_step>", session "<session>/<loop>_<i>", and a
      variable scope with the item variable and a `loop` helper object.
    - Iterations see the flow's results/inputs but cannot overwrite them.
    - concurrency > 1 runs iterations in parallel (asyncio.Semaphore); if one
      iteration fails, the remaining ones are cancelled (asyncio.TaskGroup).
    - A pause takes effect before an iteration's next step; iterations
      running in parallel finish the step they are in.
    - An iteration that reaches a HITL step waits; the other iterations
      still run, then the loop (and the run) waits for input. On resume,
      completed iterations are replayed from their stored results.
    - output_mode 'all' returns the list of iteration results, 'last_only'
      only the last one.
    - on_error: 'fail' (default) stops the loop at the first failing
      iteration (in parallel: the others are cancelled) and fails the run;
      'continue' leaves failed iterations out of the results; 'collect'
      puts {error, failed_step, item} in their place. The failed steps stay
      visible in the run; a resumed loop retries them.
    - flow_ref instead of steps: each iteration runs that flow (a `flow`
      step), with the item as the input named like item_var plus the
      loop's other inputs.
    """

    def __init__(
        self,
        dispatcher: NodeDispatcher,
        input_resolver: InputResolverService | None = None,
    ) -> None:
        self.dispatcher = dispatcher
        self.input_resolver = input_resolver or InputResolverService()

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        items = self._resolve_items(step, context, resolved_inputs)
        item_var = step.item_var or "item"
        sub_steps: list[FlowStep] = step.steps or [self._flow_body(step, item_var, resolved_inputs)]
        concurrency = step.concurrency or 1
        total_items = len(items)
        loop_path = context.path_for(step.id)

        logger.info(
            f"Executing loop step '{loop_path}' for {total_items} items "
            f"(concurrency={concurrency}, item_var='{item_var}')..."
        )

        async def _execute_iteration(index: int, item_value: Any) -> Any:
            iteration_inputs = {
                **context.scope_inputs,
                **resolved_inputs,
                item_var: item_value,
                "loop": {
                    "index": index + 1,
                    "index0": index,
                    "total": total_items,
                    "is_first": index == 0,
                    "is_last": index == total_items - 1,
                },
            }
            iter_context = context.child(
                path_prefix=f"{loop_path}[{index}]",
                session_id=f"{context.session_id}/{step.id}_{index}",
                # Copy: iterations must not leak results into each other or
                # into the parent scope.
                scope_results=dict(context.scope_results),
                scope_inputs=iteration_inputs,
            )

            try:
                return await run_step_sequence(
                    self.dispatcher, self.input_resolver, sub_steps, iter_context
                )
            except AwaitingInputError as exc:
                # The other iterations keep working; the loop waits at the end.
                waiting.append(exc)
                return None
            except FlowPausedError as exc:
                # Parallel iterations finish the step they are in, then stop
                # too; nothing running is cancelled
                paused.append(exc)
                return None
            except StepFailedError as exc:
                if step.on_error == "fail":
                    raise
                logger.warning(f"Loop '{loop_path}': iteration {index + 1} failed ({step.on_error}): {exc}")
                failed[index] = {"error": str(exc.cause) or type(exc.cause).__name__,
                                 "failed_step": exc.path, "item": item_value}
                return None

        waiting: list[AwaitingInputError] = []
        paused: list[FlowPausedError] = []
        failed: dict[int, dict[str, Any]] = {}

        if concurrency > 1:
            semaphore = asyncio.Semaphore(concurrency)

            async def _bounded(index: int, item_value: Any) -> Any:
                async with semaphore:
                    return await _execute_iteration(index, item_value)

            try:
                async with asyncio.TaskGroup() as group:
                    tasks = [
                        group.create_task(_bounded(i, item))
                        for i, item in enumerate(items)
                    ]
            except ExceptionGroup as eg:
                # Surface the first real failure (StepFailedError with the
                # innermost path) instead of an ExceptionGroup.
                raise eg.exceptions[0] from None
            results = [task.result() for task in tasks]
        else:
            results = [
                await _execute_iteration(i, item) for i, item in enumerate(items)
            ]

        if paused:
            raise paused[0]
        if waiting:
            raise waiting[0]
        if failed:
            state = context.step_state(step)
            state.inputs = {**(state.inputs or {}), "failed_iterations": len(failed), "on_error": step.on_error}
            if step.on_error == "collect":
                results = [failed.get(i, result) for i, result in enumerate(results)]
            else:
                results = [result for i, result in enumerate(results) if i not in failed]
        if step.output_mode == "last_only":
            return results[-1] if results else None
        return results

    @staticmethod
    def _flow_body(step: FlowStep, item_var: str, resolved_inputs: dict[str, Any]) -> FlowStep:
        """The loop body for `flow_ref`: one flow step that gets the item
        (as input `item_var`) and the loop's other inputs."""
        passed = {
            name: f"{{{{ {name} }}}}"
            for name in (item_var, *resolved_inputs)
            if name not in ("items", "over", "loop_over")
        }
        return FlowStep(id=step.flow_ref or "flow", type=StepType.FLOW, flow_ref=step.flow_ref, inputs=passed)

    def _resolve_items(
        self,
        step: FlowStep,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> list[Any]:
        """Resolves the iteration target (from inputs or the step's
        loop_over/over/items field) into a list."""
        raw_items = (
            resolved_inputs.get("items")
            or resolved_inputs.get("over")
            or resolved_inputs.get("loop_over")
        )
        if raw_items is None:
            raw_items = step.loop_over or step.over or step.items

        if raw_items is None:
            logger.warning(f"Loop step '{step.id}' received no items to iterate over.")
            return []

        # Evaluate Jinja expressions such as "{{ steps.generate_topics }}"
        if isinstance(raw_items, str) and "{{" in raw_items:
            jinja_context = self.input_resolver.build_context(
                context.scope_results, context.scope_inputs
            )
            raw_items = self.input_resolver.resolve_value(raw_items, jinja_context, "over")

        # Parse stringified lists rendered by Jinja (e.g. "['a', 'b']")
        if isinstance(raw_items, str):
            cleaned = raw_items.strip()
            if cleaned.startswith("[") and cleaned.endswith("]"):
                try:
                    raw_items = json.loads(cleaned)
                except Exception:
                    try:
                        raw_items = ast.literal_eval(cleaned)
                    except Exception:
                        pass

        return raw_items if isinstance(raw_items, list) else [raw_items]
