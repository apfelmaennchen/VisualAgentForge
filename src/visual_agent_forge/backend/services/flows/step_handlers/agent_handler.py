"""Visual Agent Forge - Agent Step Handler."""

from __future__ import annotations

from typing import Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.schemas.flows import FlowStep
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.job_service import run_agent_worker


class AgentStepHandler(BaseStepHandler):
    """Executes an AGENT step within a flow DAG using JobExecutionFactory

    and the central job worker. Attaches flow_id and task_id tracing metadata
    for downstream telemetry.
    """

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        job_id = context.tracker.step_job_ids[step.id]
        agent_id = step.agent_id or "default_agent"
        session_id = context.tracker.session_id

        if not step.task_id:
            raise ValueError(f"Flow step '{step.id}' requires a 'task_id'.")

        # 1. Resolve complete executable context via Factory
        job_ctx = JobExecutionFactory.resolve_job(
            project=context.project,
            session_id=session_id,
            job_id=job_id,
            agent_id=agent_id,
            task_id=step.task_id,
            task_inputs=resolved_inputs,
            isolated=True,
        )

        # 2. Attach DAG flow context metadata to JobContext for telemetry tracing
        job_ctx.flow_id = getattr(context, "flow_id", None) or getattr(
            context.tracker, "flow_id", None
        )
        job_ctx.flow_exec_id = getattr(
            context, "flow_execution_id", None
        ) or getattr(context, "execution_id", None)

        job_ctx.task_id = step.task_id

        logger.info(
            f"Executing Flow Step '{step.id}' (Flow: {job_ctx.flow_id}, Job: {job_id}) "
            f"via Factory & run_agent_worker with format constraint: {job_ctx.response_format}..."
        )

        # 3. Pass single JobContext object to worker
        return await run_agent_worker(job_ctx)