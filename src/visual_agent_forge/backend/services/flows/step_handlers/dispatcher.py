"""
Visual Agent Forge - Step Node Dispatcher
==========================================
Routes flow steps to their designated BaseStepHandler strategy based on StepType.
"""

from __future__ import annotations

from typing import Any
from visual_agent_forge.backend.schemas.flows import FlowStep, StepType
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)


class NodeDispatcher:
    """Registry and dispatcher for step execution handlers."""

    def __init__(self) -> None:
        self._handlers: dict[StepType, BaseStepHandler] = {}

    def register_handler(
        self, step_type: StepType, handler: BaseStepHandler
    ) -> None:
        """Registers a handler for a specific StepType enum."""
        self._handlers[step_type] = handler

    async def dispatch(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        """Dispatches step execution to the registered handler.
        :rtype: Any
        """
        handler = self._handlers.get(step.type)
        if not handler:
            raise ValueError(
                f"No handler registered for step type '{step.type}' (step '{step.id}')."
            )

        return await handler.execute(
            step=step,
            step_index=step_index,
            context=context,
            resolved_inputs=resolved_inputs,
        )