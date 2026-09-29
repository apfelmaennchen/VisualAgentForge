"""
Visual Agent Forge - Condition Step Handler
===========================================
Evaluates a condition on earlier results and runs the 'then' or 'else'
branch.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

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
    run_step_sequence,
)
from visual_agent_forge.schemas.flows import FlowStep

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.step_handlers.dispatcher import (
        NodeDispatcher,
    )


class ConditionStepHandler(BaseStepHandler):
    """
    Executes a CONDITION step.

    - The condition is a deterministic expression on earlier results and
      inputs, e.g. ``steps.classify.category == 'invoice'``; undefined names
      fail the step instead of silently counting as false.
    - The chosen branch runs in the same session, with paths
      "<step>.then.<sub_step>" / "<step>.else.<sub_step>".
    - Branch steps see the enclosing scope's results; their own results stay
      inside the branch. The condition step's result is the last result of
      the branch that ran (steps that produced none, like a nested condition
      that ran no branch, are skipped) (None if that branch is empty), so later steps can
      use ``{{ steps.<condition_id> }}`` whichever branch ran.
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
        variables = {**context.scope_inputs, **resolved_inputs}
        jinja_context = self.input_resolver.build_context(context.scope_results, variables)
        value = self.input_resolver.evaluate(step.condition or "", jinja_context, "condition")
        branch = "then" if value else "else"

        state = context.step_state(step)
        state.inputs = {**(state.inputs or {}), "condition": bool(value), "branch": branch}
        await context.notify_step(state)

        path = context.path_for(step.id)
        logger.info(f"Condition '{path}' is {bool(value)}: running '{branch}' branch.")

        steps = (step.then_steps if value else step.else_steps) or []
        if not steps:
            return None
        branch_context = context.child(
            path_prefix=f"{path}.{branch}",
            session_id=context.session_id,
            scope_results=dict(context.scope_results),
            scope_inputs=variables,
        )
        return await run_step_sequence(
            self.dispatcher, self.input_resolver, steps, branch_context
        )
