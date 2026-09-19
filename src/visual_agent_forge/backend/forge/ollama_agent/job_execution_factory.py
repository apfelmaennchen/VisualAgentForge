"""
Visual Agent Forge - Job Execution Factory
===========================================
Resolves incoming execution requests (Task-driven or Agent+Prompt-driven)
into a unified JobContext for execution by background workers.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from jinja2 import StrictUndefined, Template
from pydantic import BaseModel

from visual_agent_forge.backend.core.task_loader import TaskLoader
from visual_agent_forge.backend.schemas.jobs import JobRequest
from visual_agent_forge.backend.schemas.task import TaskConfig


@dataclass
class JobContext:
    agent_id: str
    prompt: str
    task_config: TaskConfig | None = None
    response_format: dict[str, Any] | str | None = None


class JobExecutionFactory:

    @classmethod
    def resolve_job(cls, req: JobRequest, project_dir: Path) -> JobContext:
        final_prompt: str | None = None
        task_config: TaskConfig | None = None
        response_format: dict[str, Any] | str | None = None

        # ------------------------------------------------------------------
        # 1. Agent ID auflösen & bereinigen
        # ------------------------------------------------------------------
        resolved_agent_id: str | None = req.agent_id or getattr(req, "agent", None)

        if resolved_agent_id and resolved_agent_id.endswith(".md"):
            resolved_agent_id = resolved_agent_id[:-3]

        if not resolved_agent_id:
            raise HTTPException(
                status_code=422,
                detail="Request must provide an 'agent_id'.",
            )

        agent_file = project_dir / "agents" / f"{resolved_agent_id}.md"
        if not agent_file.exists():
            raise HTTPException(
                status_code=404,
                detail=f"Agent '{resolved_agent_id}' not found in project scope.",
            )

        # ------------------------------------------------------------------
        # 2. Prompt & Format auflösen
        # ------------------------------------------------------------------
        task_identifier = req.task_id or getattr(req, "task", None)

        if task_identifier:
            # FALL A: Task-basierter Aufruf
            clean_task_id = (
                task_identifier.removesuffix(".md")
            )
            task_file = project_dir / "tasks" / f"{clean_task_id}.md"

            if not task_file.exists():
                raise HTTPException(
                    status_code=404,
                    detail=f"Task '{clean_task_id}' not found in project scope.",
                )

            task_config = TaskLoader.load_from_file(task_file)

            # Template Rendering
            prompt_template = task_config.prompt_template or ""
            inputs = req.task_inputs or {}

            try:
                template = Template(prompt_template, undefined=StrictUndefined)
                final_prompt = template.render(**inputs)
            except Exception as err:
                raise HTTPException(
                    status_code=422,
                    detail=f"Task template rendering failed: {err}",
                )

            # Format aus der Task-Konfiguration lesen
            output_schema = getattr(task_config, "output_schema", None)
            output_format = getattr(task_config, "output_format", None)

            if output_schema:
                response_format = output_schema
            elif output_format == "json":
                response_format = {"type": "json_object"}

        else:
            # FALL B: Ad-hoc Direct Prompt Call
            final_prompt = req.prompt

            # Format direkt aus dem Request verarbeiten (falls übergeben)
            raw_format = getattr(req, "response_format", None)
            if raw_format is not None:
                if isinstance(raw_format, type) and issubclass(raw_format, BaseModel):
                    response_format = raw_format.model_json_schema()
                elif isinstance(raw_format, BaseModel):
                    response_format = raw_format.model_dump()
                else:
                    response_format = raw_format

        # ------------------------------------------------------------------
        # 3. Final Prompt Check
        # ------------------------------------------------------------------
        if not final_prompt or not final_prompt.strip():
            raise HTTPException(
                status_code=400,
                detail="Resolved user prompt is empty.",
            )

        return JobContext(
            agent_id=resolved_agent_id,
            prompt=final_prompt.strip(),
            task_config=task_config,
            response_format=response_format,
        )