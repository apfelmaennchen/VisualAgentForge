"""
Visual Agent Forge - Loop Step Handler
======================================
Executes nested flow steps in a loop over an iterable target sequence.
Supports sequential or parameter-controlled parallel execution via asyncio.Semaphore.

License:        SPDX-License-Identifier: MIT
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
    run_step_sequence,
)
from visual_agent_forge.schemas.flows import FlowStep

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
    - An iteration that reaches a HITL step waits; the other iterations
      still run, then the loop (and the run) waits for input. On resume,
      completed iterations are replayed from their stored results.
    - output_mode 'all' returns the list of iteration results, 'last_only'
      only the last one.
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
        if not step.steps:
            # Accepted by FlowStep validation for forward compatibility; sub-flow
            # execution arrives with the sub-flow node (roadmap M2).
            raise ValueError(
                f"Loop step '{step.id}': 'flow_ref' is not supported yet, "
                "define nested 'steps' instead."
            )

        items = self._resolve_items(step, context, resolved_inputs)
        sub_steps: list[FlowStep] = step.steps
        item_var = step.item_var or "item"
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

        waiting: list[AwaitingInputError] = []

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

        if waiting:
            raise waiting[0]
        if step.output_mode == "last_only":
            return results[-1] if results else None
        return results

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
