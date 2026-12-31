"""
Visual Agent Forge - Human-in-the-Loop Step Handler
===================================================
Stops the run at a HITL step until a human has answered.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any

from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.flows.step_handlers.step_runner import (
    AwaitingInputError,
)
from visual_agent_forge.schemas.flows import FlowStep
from visual_agent_forge.schemas.forms import validate_form_values


class HitlStepHandler(BaseStepHandler):
    """
    Executes a HITL step.

    Reaching the step renders what the reviewer sees (message, show, form
    with defaults) into StepRunState.request and raises AwaitingInputError:
    the run stops with status awaiting_input, nothing keeps running. The
    answer is submitted via FlowRunManager.submit_input, which stores the
    form values as the step result and marks it completed; the resumed run
    then replays it like any other completed step.
    """

    def __init__(self, input_resolver: InputResolverService | None = None) -> None:
        self.input_resolver = input_resolver or InputResolverService()

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        variables = {**context.scope_inputs, **resolved_inputs}
        jinja = self.input_resolver.build_context(context.scope_results, variables)
        resolver = self.input_resolver

        form = [
            {
                **field.model_dump(mode="json", exclude={"default", "items"}),
                "default": resolver.resolve_value(field.default, jinja, f"form.{field.name}"),
                # A checklist's items from the run's data, like its default
                "items": resolver.resolve_value(field.items, jinja, f"form.{field.name}.items"),
            }
            for field in step.form or []
        ]
        state = context.step_state(step)
        state.request = {
            "message": resolver.render_text(step.message or "", jinja, "message"),
            "show": resolver.resolve_value(step.show, jinja, "show"),
            "form": form,
        }
        raise AwaitingInputError(context.path_for(step.id))


def validate_answer(form: list[dict[str, Any]], values: dict[str, Any]) -> dict[str, Any]:
    """Checks and normalises an answer against the rendered form (see
    validate_form_values; defaults were shown pre-filled in the form)."""
    return validate_form_values(form, values)
