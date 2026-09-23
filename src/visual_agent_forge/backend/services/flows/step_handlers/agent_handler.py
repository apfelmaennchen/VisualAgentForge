"""Visual Agent Forge - Agent Step Handler."""

from __future__ import annotations

from typing import Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.schemas.flows import FlowStep


class AgentStepHandler(BaseStepHandler):
    """Executes an AGENT step as a regular job via JobExecutionFactory and the
    central job worker. The job runs isolated (no chat history) in the
    context's session and carries flow_id / flow_exec_id / task_id tracing
    metadata, so it can be found again in the session history.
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
            isolated=True,
        )
        job_ctx.flow_id = context.run.flow_id
        job_ctx.flow_exec_id = context.run.execution_id

        logger.info(
            f"Executing flow step '{context.path_for(step.id)}' "
            f"(flow: {job_ctx.flow_id}, run: {job_ctx.flow_exec_id}, job: {job_id})"
        )
        return await run_agent_worker(job_ctx)
