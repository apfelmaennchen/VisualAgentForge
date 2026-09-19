"""
Visual Agent Forge - Agent Step Handler
========================================
Delegates flow step execution by leveraging TaskLoader to load task templates,
rendering variables, and executing via run_agent_worker.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Template

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.flows import FlowStep
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.backend.core.task_loader import TaskLoader
from visual_agent_forge.config import settings


class AgentStepHandler(BaseStepHandler):
    """Executes an AGENT step using TaskLoader and the central job worker."""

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
        task_id = step.task_id

        if not task_id:
            raise ValueError(f"Flow step '{step.id}' requires a 'task_id'.")

        # Locate task file path using standard project directory layout
        project_dir = Path(context.project.path)
        tasks_dir = context.project.tasks_dir or (project_dir / settings.TASKS_DIRNAME)
        clean_task_id = task_id.removesuffix(".md").removesuffix(".task")

        task_file_path = tasks_dir / f"{clean_task_id}.md"
        if not task_file_path.exists():
            task_file_path = tasks_dir / f"{clean_task_id}.task.md"

        if not task_file_path.exists():
            raise FileNotFoundError(
                f"Task specification file not found for '{task_id}' at {task_file_path}"
            )

        # 1. Load task configuration using the established TaskLoader utility
        task_config = TaskLoader.load_from_file(task_file_path)
        output_format = task_config.output_format or None
        output_schema = task_config.output_schema or None
        # ToDo Check why response format e.g. 'json' does not need to be handed over to agent

        # 2. Render the prompt template body using resolved step inputs
        template = Template(task_config.prompt_template)
        prompt = template.render(**resolved_inputs)

        logger.info(
            f"Executing Flow Step '{step.id}' (Job: {job_id}) via TaskLoader & run_agent_worker "
            f"with format constraint: {output_format} ..."
        )

        # 3. Delegate to central background worker
        return await run_agent_worker(
            job_id=job_id,
            agent_id=agent_id,
            prompt=prompt,
            session_id=session_id,
            project=context.project,
            isolated=True,
            response_format=output_schema,
        )
