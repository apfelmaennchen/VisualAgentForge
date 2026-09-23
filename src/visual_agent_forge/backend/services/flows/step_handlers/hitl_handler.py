"""
Visual Agent Forge - Human-in-the-Loop Step Handler
===================================================
Stops the run at a HITL step until a human has answered.

License:        SPDX-License-Identifier: MIT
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
from visual_agent_forge.schemas.flows import FlowStep, FormField, FormFieldType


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
                **field.model_dump(mode="json", exclude={"default"}),
                "default": resolver.resolve_value(field.default, jinja, f"form.{field.name}"),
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
    """Checks and normalises an answer against the rendered form.

    Returns the values to store as step result; raises ValueError with a
    readable message otherwise. Unknown keys are rejected so typos in API
    calls do not go unnoticed.
    """
    fields = [FormField.model_validate(f) for f in form]
    known = {f.name for f in fields}
    unknown = sorted(set(values) - known)
    if unknown:
        raise ValueError(f"Unknown field(s): {', '.join(unknown)}.")

    answer: dict[str, Any] = {}
    for field in fields:
        value = values.get(field.name)
        if field.type is FormFieldType.BOOL:
            answer[field.name] = _to_bool(value)
            continue
        if value is None or (isinstance(value, str) and not value.strip()):
            if field.required:
                raise ValueError(f"'{field.label or field.name}' is required.")
            answer[field.name] = None
            continue
        if field.type is FormFieldType.NUMBER:
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"'{field.label or field.name}' must be a number.") from None
            answer[field.name] = int(number) if number.is_integer() else number
        elif field.type is FormFieldType.CHOICE:
            if value not in field.options:
                raise ValueError(
                    f"'{field.label or field.name}' must be one of: {', '.join(field.options)}."
                )
            answer[field.name] = value
        else:
            answer[field.name] = value if isinstance(value, str) else str(value)
    return answer


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)
