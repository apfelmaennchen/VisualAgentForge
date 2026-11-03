"""Visual Agent Forge - Agent Step Handler."""

from __future__ import annotations

from typing import Any

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.schemas.flow_runs import StepTelemetry
from visual_agent_forge.schemas.flows import FlowConfig, FlowStep


def step_telemetry(telemetry: Any) -> StepTelemetry | None:
    """A turn's telemetry in short, for the step's card: the fullest context
    (each model call sees the whole conversation so far, so the largest one
    decides whether the step fits), tokens and where the time went."""
    phases = getattr(telemetry, "phases", None)
    if telemetry is None or phases is None:
        return None
    calls = [p for p in phases if str(getattr(p.phase_type, "value", p.phase_type)) != "tool_execution"]
    tools = [p for p in phases if p not in calls]
    return StepTelemetry(
        model=getattr(telemetry, "model", None),
        num_ctx=int(getattr(telemetry, "context_limit", 0) or 0),
        context_tokens=max((p.prompt_tokens + p.eval_tokens for p in calls), default=0),
        tokens_in=sum(p.prompt_tokens for p in calls),
        tokens_out=sum(p.eval_tokens for p in calls),
        model_calls=len(calls),
        model_seconds=round(sum(p.wall_duration for p in calls), 2),
        tool_seconds=round(sum(p.wall_duration for p in tools), 2),
        load_seconds=round(sum(p.gpu_load_sec for p in calls), 2),
        cut_off=any(p.done_reason == "length" for p in calls),
    )


def uses_session_history(step: FlowStep, flow: FlowConfig) -> bool:
    """Step setting wins over the flow setting; default is isolated."""
    return step.session_history if step.session_history is not None else flow.session_history


class AgentStepHandler(BaseStepHandler):
    """Executes an AGENT step as a regular job (resolve_job) and the
    central job worker, in the context's session. By default the job runs
    isolated (only its task prompt); with session_history it also sees the
    session's earlier turns. Jobs carry flow_id / flow_exec_id / task_id
    tracing metadata, so they can be found again in the session history.
    """

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        if not step.task_id:
            raise ValueError(f"Flow step '{step.id}' requires a 'task_id'.")

        job_id = context.step_state(step).job_id
        agent_id = step.agent_id or "vaf_default"

        job_ctx = resolve_job(
            project=context.project,
            session_id=context.session_id,
            job_id=job_id,
            agent_id=agent_id,
            task_id=step.task_id,
            task_inputs=resolved_inputs,
            isolated=not uses_session_history(step, context.flow_config),
        )
        job_ctx.flow_id = context.run.flow_id
        job_ctx.flow_exec_id = context.run.execution_id
        try:
            state = context.step_state(step)
            state.model = agent_loader.load_from_file(job_ctx.agent_file_path).model
            await context.notify_step(state)  # the run view shows the model while it runs
        except Exception:
            pass  # informational only; the job reports broken agent files

        logger.info(
            f"Executing flow step '{context.path_for(step.id)}' "
            f"(flow: {job_ctx.flow_id}, run: {job_ctx.flow_exec_id}, job: {job_id})"
        )
        result = await run_agent_worker(job_ctx)
        context.step_state(step).telemetry = step_telemetry(job_ctx.telemetry)
        return result
