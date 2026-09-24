"""
Visual Agent Forge - Job Execution Factory
==========================================
Constructs and validates executable JobContext instances from raw HTTP requests,
flow steps, or direct code invocations.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from jinja2 import StrictUndefined, Template
from pydantic import BaseModel

from visual_agent_forge.backend.core.task_loader import TaskLoader
from visual_agent_forge.schemas.jobs import JobRequest
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.schemas.task import TaskConfig
from visual_agent_forge.config import settings


def generate_job_id(prefix: str = "job") -> str:
    """Generates a standard execution job identifier."""
    return f"{prefix}-{uuid4().hex[:10]}"


@dataclass
class JobContext:
    """Unified payload carrying all runtime context required by run_agent_worker."""
    job_id: str
    session_id: str
    agent_id: str
    agent_file_path: Path
    prompt: str
    project: ProjectContext
    images: list[str] | None = None
    response_format: dict[str, Any] | str | None = None
    isolated: bool = False
    task_config: TaskConfig | None = None
    # Tracing metadata, set by flow step handlers
    task_id: str | None = None
    flow_id: str | None = None
    flow_exec_id: str | None = None
    # Approval function of a calling job (sub-agents ask where the user
    # watches, i.e. in the parent job); None = the job asks itself
    approve: Any = None


class JobExecutionFactory:

    @classmethod
    def resolve_task_file(cls, project_dir: Path, task_id: str) -> Path:
        """Centralized resolution for task files."""
        clean_id = task_id.removesuffix(".md").removesuffix(".task")
        tasks_dir = project_dir / "tasks"

        for file_path in (tasks_dir / f"{clean_id}.md", tasks_dir / f"{clean_id}.task.md"):
            # The id is a file name: '../x' must not leave tasks/
            if file_path.resolve().parent == tasks_dir.resolve() and file_path.is_file():
                return file_path
        raise FileNotFoundError(f"Task specification '{task_id}' not found in project scope.")

    @classmethod
    def resolve_agent_file(cls, project: ProjectContext, agent_id: str) -> tuple[str, Path]:
        """Resolves clean agent ID and checks file existence in project scope."""
        if not agent_id:
            raise ValueError("Execution requires an 'agent_id'.")

        clean_agent_id = agent_id.removesuffix(".md")
        project_dir = Path(project.path)
        agents_dir = project.agents_dir or (project_dir / settings.AGENTS_DIRNAME)
        agent_file_path = Path(agents_dir) / f"{clean_agent_id}.md"

        # The id is a file name: '../x' must not leave agents/
        if agent_file_path.resolve().parent != Path(agents_dir).resolve() or not agent_file_path.is_file():
            raise FileNotFoundError(f"Agent spec '{agent_id}' not found at {agent_file_path}.")

        return clean_agent_id, agent_file_path

    @classmethod
    def render_task_prompt(cls, task_config: TaskConfig, inputs: dict[str, Any]) -> str:
        """The task's prompt with its inputs; a missing input is an error.
        The same for flow steps and a task loaded into the chat."""
        try:
            template = Template(task_config.prompt_template or "", undefined=StrictUndefined)
            return template.render(**inputs)
        except Exception as err:
            raise ValueError(f"Task template rendering failed: {err}") from err

    @classmethod
    def resolve_job(
        cls,
        project: ProjectContext,
        session_id: str,
        agent_id: str,
        prompt: str | None = None,
        images: list[str] | None = None,
        task_id: str | None = None,
        task_inputs: dict[str, Any] | None = None,
        job_id: str | None = None,
        raw_response_format: Any = None,
        isolated: bool = False,
    ) -> JobContext:
        """Resolves task, agent, and project contexts into a ready-to-run JobContext."""

        if not project.db_path:
            raise ValueError("Project configuration is missing 'db_path'.")

        # 1. Resolve Agent File & ID
        clean_agent_id, agent_file_path = cls.resolve_agent_file(project, agent_id)
        project_dir = Path(project.path)

        final_prompt: str | None = None
        task_config: TaskConfig | None = None
        response_format: dict[str, Any] | str | None = None

        # 2. Resolve Task Prompt & Response Format
        if task_id:
            task_file = cls.resolve_task_file(project_dir, task_id)
            task_config = TaskLoader.load_from_file(task_file)

            final_prompt = cls.render_task_prompt(task_config, task_inputs or {})

            output_schema = getattr(task_config, "output_schema", None)
            output_format = getattr(task_config, "output_format", None)

            if output_schema:
                response_format = output_schema
            elif output_format == "json":
                response_format = {"type": "json_object"}

        else:
            final_prompt = prompt
            if raw_response_format is not None:
                if isinstance(raw_response_format, type) and issubclass(raw_response_format, BaseModel):
                    response_format = raw_response_format.model_json_schema()
                elif isinstance(raw_response_format, BaseModel):
                    response_format = raw_response_format.model_dump()
                else:
                    response_format = raw_response_format

        if not final_prompt or not final_prompt.strip():
            raise ValueError("Resolved user prompt is empty.")

        return JobContext(
            job_id=job_id or generate_job_id(),
            session_id=session_id,
            agent_id=clean_agent_id,
            agent_file_path=agent_file_path,
            prompt=final_prompt.strip(),
            project=project,
            images=images,
            response_format=response_format,
            isolated=isolated,
            task_config=task_config,
            task_id=task_id,
        )

    @classmethod
    def resolve_from_request(
        cls,
        req: JobRequest,
        project: ProjectContext,
        session_id: str,
        job_id: str | None = None,
        isolated: bool = False,
    ) -> JobContext:
        """Convenience wrapper for JobRequest objects."""
        resolved_agent = req.agent_id or getattr(req, "agent", None)
        task_identifier = req.task_id or getattr(req, "task", None)

        return cls.resolve_job(
            project=project,
            session_id=session_id,
            job_id=job_id,
            agent_id=resolved_agent,
            prompt=req.prompt,
            images=getattr(req, "images", None),
            task_id=task_identifier,
            task_inputs=req.task_inputs,
            raw_response_format=getattr(req, "response_format", None),
            isolated=isolated,
        )