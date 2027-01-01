"""
Visual Agent Forge - Sub-flow Step Handler
==========================================
Runs another flow as one step (`type: flow`, `flow_ref: <flow id>`): a
building block used by several flows, or a loop body (`loop` with
`flow_ref`, see the loop handler).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.flows.step_handlers.step_runner import run_step_sequence
from visual_agent_forge.schemas.flows import FlowConfig, FlowStep
from visual_agent_forge.schemas.forms import FormFieldType, validate_form_values

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.step_handlers.dispatcher import NodeDispatcher

# Flows inside flows inside flows: deeper is almost certainly a mistake
MAX_FLOW_DEPTH = 5


def sub_flow_inputs(flow: FlowConfig, values: dict[str, Any]) -> dict[str, Any]:
    """The inputs a sub-flow gets: checked against its declared inputs
    (required, types, defaults), like a run started from the UI. Values
    passed from a step result keep their structure: a text input fed with a
    list or dict gets the list or dict, not its text form."""
    if not flow.inputs:
        return dict(values)
    checked = validate_form_values(flow.inputs, values, use_defaults=True)
    for field in flow.inputs:
        original = values.get(field.name)
        if field.type in (FormFieldType.TEXT, FormFieldType.TEXTAREA) and isinstance(original, (dict, list)):
            checked[field.name] = original
    return checked


def flow_result(flow: FlowConfig, results: dict[str, Any], inputs: dict[str, Any],
                resolver: InputResolverService) -> Any:
    """A sub-flow's result, by the same rule as a run's output: its
    `output` (a step id or an expression), else the last top-level step with
    a result that is not a review step. Raises if `output` fails."""
    declared = (flow.output or "").strip()
    if declared in results:
        return results[declared]
    if declared:
        context = resolver.build_context(results, inputs)
        return resolver.resolve_value(declared if "{{" in declared else f"{{{{ {declared} }}}}", context, "output")
    for step in reversed(flow.steps):
        if step.type.value != "hitl" and results.get(step.id) is not None:
            return results[step.id]
    return None


class FlowStepHandler(BaseStepHandler):
    """
    Executes a FLOW step.

    - Its steps run in the same run and session, with paths
      "<step>.<sub_step>"; they see only their own results and the inputs
      mapped in the step (checked against the sub-flow's declared inputs).
    - The step's result is the sub-flow's result (see flow_result).
    - A flow that (indirectly) runs itself, or nesting deeper than
      MAX_FLOW_DEPTH, fails the step.
    - Review steps and failures inside behave as anywhere else: the run
      waits, or the step fails with the path of the inner step.
    """

    def __init__(
        self,
        dispatcher: NodeDispatcher,
        input_resolver: InputResolverService | None = None,
        flow_loader: FlowLoaderService | None = None,
    ) -> None:
        self.dispatcher = dispatcher
        self.input_resolver = input_resolver or InputResolverService()
        self.flow_loader = flow_loader or FlowLoaderService()

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        flow_id = step.flow_ref or ""
        stack = context.flow_stack or (context.flow_config.id,)
        if flow_id in stack:
            raise ValueError(f"Flow '{flow_id}' would run itself ({' > '.join((*stack, flow_id))}).")
        if len(stack) >= MAX_FLOW_DEPTH:
            raise ValueError(f"Flows can be nested at most {MAX_FLOW_DEPTH} deep ({' > '.join(stack)}).")

        flow = self.flow_loader.load_flow_by_id(flow_id, Path(context.project.path))
        inputs = sub_flow_inputs(flow, resolved_inputs)
        path = context.path_for(step.id)
        logger.info(f"Flow step '{path}': running flow '{flow_id}'.")
        sub_context = context.child(
            path_prefix=path,
            session_id=context.session_id,
            scope_results={},
            scope_inputs=inputs,
        )
        # Its own settings (session_history, inline scripts) and the chain
        # of flows for the recursion check
        sub_context.flow_config = flow
        sub_context.flow_stack = (*stack, flow_id)

        await run_step_sequence(self.dispatcher, self.input_resolver, flow.steps, sub_context)
        return flow_result(flow, sub_context.scope_results, inputs, self.input_resolver)
