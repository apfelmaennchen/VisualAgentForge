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
from dataclasses import replace
import json
from typing import TYPE_CHECKING, Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    generate_job_id,
)
from visual_agent_forge.backend.schemas.flows import FlowStep
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.step_handlers.dispatcher import (
        NodeDispatcher,
    )


class LoopStepHandler(BaseStepHandler):
    """
    Executes a LOOP step over an iterable sequence of items.

    Features:
    - Parallel execution control (concurrency parameter via asyncio.Semaphore).
    - Isolated iteration state tracking to prevent race conditions during parallel execution.
    - Support for inline sub-steps ('steps') or external flow references ('flow_ref').
    - Output aggregation modes ('all' vs 'last_only').
    - Automatic parsing and Jinja resolution of target iteration sequences.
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
        # 1. Resolve raw collection expression from inputs or step attributes
        raw_items = (
            resolved_inputs.get("items")
            or resolved_inputs.get("over")
            or resolved_inputs.get("loop_over")
        )
        if raw_items is None:
            raw_items = (
                getattr(step, "items", None)
                or getattr(step, "over", None)
                or getattr(step, "loop_over", None)
            )

        if raw_items is None:
            logger.warning(f"Loop step '{step.id}' received no items to iterate over.")
            return []

        # Evaluate Jinja template expression if target is a raw template string (e.g. "{{ steps.generate_topics }}")
        if isinstance(raw_items, str) and "{{" in raw_items:
            jinja_context = {
                "steps": context.tracker.step_results,
                "inputs": context.tracker.initial_inputs,
                **context.tracker.initial_inputs,
            }
            raw_items = self.input_resolver._resolve_value(raw_items, jinja_context)

        # Safely parse stringified lists rendered by Jinja templates (e.g. "['a', 'b']")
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

        # Ensure items is an iterable list
        items: list[Any] = raw_items if isinstance(raw_items, list) else [raw_items]

        item_var: str = getattr(step, "item_var", None) or "item"
        concurrency: int = getattr(step, "concurrency", 1) or 1
        output_mode: str = getattr(step, "output_mode", "all") or "all"
        sub_steps: list[FlowStep] = getattr(step, "steps", None) or []

        if not sub_steps:
            logger.warning(f"Loop step '{step.id}' has no inner 'steps' defined.")
            return []

        total_items = len(items)
        logger.info(
            f"Executing Loop Step '{step.id}' for {total_items} items "
            f"(concurrency={concurrency}, item_var='{item_var}')..."
        )

        # 2. Sub-Routine: Single Iteration Execution
        async def _execute_iteration(index: int, item_value: Any) -> Any:
            # Build iteration-local variable scope
            loop_context = {
                "index": index + 1,
                "index0": index,
                "total": total_items,
                "is_first": index == 0,
                "is_last": index == total_items - 1,
            }

            iteration_inputs = {
                **resolved_inputs,
                item_var: item_value,
                "loop": loop_context,
            }

            # Create an isolated step_results scope for this iteration
            iteration_step_results = dict(context.tracker.step_results)

            # Pre-generate or map step_job_ids for sub-steps in this iteration
            iteration_job_ids = dict(context.tracker.step_job_ids)
            for sub in sub_steps:
                iteration_job_ids[sub.id] = (
                    f"{context.tracker.step_job_ids.get(step.id, generate_job_id())}_iter_{index}_{sub.id}"
                )

            # Dynamically instantiate tracker class to prevent circular import
            tracker_cls = type(context.tracker)
            iter_tracker = tracker_cls(
                session_id=f"{context.tracker.session_id}/loop_{index}",
                execution_id=context.tracker.execution_id,
                flow_id=context.tracker.flow_id,
                initial_inputs=iteration_inputs,
                step_results=iteration_step_results,
                step_job_ids=iteration_job_ids,
                current_step_index=0,
            )

            iter_context = replace(context, tracker=iter_tracker)

            last_sub_result: Any = None
            for sub_idx, sub_step in enumerate(sub_steps):
                # Resolve sub-step inputs using iteration scope
                sub_resolved_inputs = self.input_resolver.resolve_step_inputs(
                    step=sub_step,
                    step_results=iteration_step_results,
                    initial_inputs=iteration_inputs,
                )

                # Dispatch sub-step via central dispatcher
                last_sub_result = await self.dispatcher.dispatch(
                    step=sub_step,
                    step_index=sub_idx,
                    context=iter_context,
                    resolved_inputs=sub_resolved_inputs,
                )

                # Update iteration step results for subsequent sub-steps in same iteration
                iteration_step_results[sub_step.id] = last_sub_result

            return last_sub_result

        # 3. Execution Strategy (Sequential vs Parallel)
        results: list[Any] = []

        if concurrency > 1:
            semaphore = asyncio.Semaphore(concurrency)

            async def _sem_iteration(idx: int, item_val: Any) -> Any:
                async with semaphore:
                    return await _execute_iteration(idx, item_val)

            tasks = [_sem_iteration(i, item) for i, item in enumerate(items)]
            results = list(await asyncio.gather(*tasks))
        else:
            # Sequential execution (concurrency == 1)
            for i, item in enumerate(items):
                res = await _execute_iteration(i, item)
                results.append(res)

        # 4. Result Formatting
        if output_mode == "last_only":
            return results[-1] if results else None
        return results