"""Visual Agent Forge - Agent Step Handler."""

from __future__ import annotations

from typing import Any

from visual_agent_forge.backend.core.agent_loader import AgentLoader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.schemas.flows import FlowConfig, FlowStep


def uses_session_history(step: FlowStep, flow: FlowConfig) -> bool:
    """Step setting wins over the flow setting; default is isolated."""
    return step.session_history if step.session_history is not None else flow.session_history


class AgentStepHandler(BaseStepHandler):
    """Executes an AGENT step as a regular job via JobExecutionFactory and the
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
        agent_id = step.agent_id or "default_agent"

        job_ctx = JobExecutionFactory.resolve_job(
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
            state.model = AgentLoader.load_from_file(job_ctx.agent_file_path).model
            await context.notify_step(state)  # the run view shows the model while it runs
        except Exception:
            pass  # informational only; the job reports broken agent files

        logger.info(
            f"Executing flow step '{context.path_for(step.id)}' "
            f"(flow: {job_ctx.flow_id}, run: {job_ctx.flow_exec_id}, job: {job_id})"
        )
        return await run_agent_worker(job_ctx)
