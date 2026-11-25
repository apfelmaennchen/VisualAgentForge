"""
Visual Agent Forge - Job Execution Factory
==========================================
Builds the JobContext the job worker runs, from a POST /jobs/run request,
a flow step or a sub-agent call: resolves the agent and task files (inside
the project) and renders the task's prompt with its inputs. Plain
functions: nothing here keeps state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment
from pydantic import BaseModel

from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.forge.tools.tool_executor import frame_external
from visual_agent_forge.schemas.jobs import JobRequest
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.schemas.task_files import TaskConfig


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
    # A sub-agent: runs in its caller's job slot, since the caller only waits
    # for it (see job_slots)
    nested: bool = False
    # Where outside content in the job's context came from before its first
    # tool call (a sub-agent: its caller's); see tool_executor.EXTERNAL_SEEN_KEY
    external_seen: set[str] | None = None
    # The turn's telemetry once the job completed: a flow step keeps a summary
    telemetry: Any = None


# A placeholder on a line of its own is a block of data (a mail, a
# transcript, an earlier step's result); one inside a sentence is a
# parameter (a name, a language) and stays as it is
_BLOCK_PLACEHOLDER = re.compile(r"^([ \t]*)\{\{-?\s*(.+?)\s*-?\}\}[ \t]*$", re.MULTILINE)
_NAME = re.compile(r"[\w.]+")


def _framed_blocks(template: str) -> str:
    def frame(match: re.Match) -> str:
        expression = match.group(2)
        name = (_NAME.match(expression) or _NAME.search(expression) or ["data"])[0]
        return f"{match.group(1)}{{{{ ({expression}) | external_data('{name}') }}}}"
    return _BLOCK_PLACEHOLDER.sub(frame, template)


# Sandboxed like the flows' templates: a task file may come from a model (the
# builder drafts them), and a plain environment runs whatever Python a
# template reaches through attributes ({{ cycler.__init__.__globals__ ... }})
_ENV = SandboxedEnvironment(undefined=StrictUndefined)
_ENV.filters["external_data"] = lambda value, name: frame_external(str(value), "input", name)


def render_task_prompt(task_config: TaskConfig, inputs: dict[str, Any], frame_inputs: bool = True) -> str:
    """The task's prompt with its inputs; a missing input is an error.
    The same for flow steps and a task loaded into the chat.

    With `frame_inputs`, an input placed on a line of its own reaches the
    model framed as data (<external_data input="mail_text">), like a tool's
    outside content: the task's text is the instruction, what it is given
    is material. Off for the prompt put into the person's own chat input."""
    source = task_config.prompt_template or ""
    try:
        template = _ENV.from_string(_framed_blocks(source) if frame_inputs else source)
        return template.render(**inputs)
    except Exception as err:
        raise ValueError(f"Task template rendering failed: {err}") from err

def resolve_job(project: ProjectContext,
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
    clean_agent_id, agent_file_path = agent_loader.agent_file(project, agent_id)

    final_prompt: str | None = None
    task_config: TaskConfig | None = None
    response_format: dict[str, Any] | str | None = None

    # 2. Resolve Task Prompt & Response Format
    if task_id:
        task_config = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, task_id))

        final_prompt = render_task_prompt(task_config, task_inputs or {})

        # Ollama's `format`: a JSON schema, or "json" for any JSON. OpenAI's
        # {"type": "json_object"} would be read as a schema of an unknown type
        if task_config.output_schema:
            response_format = task_config.output_schema
        elif task_config.output_format == "json":
            response_format = "json"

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

def job_from_request(
    req: JobRequest,
    project: ProjectContext,
    job_id: str | None = None,
    isolated: bool = False,
) -> JobContext:
    """The job of a POST /jobs/run request."""
    return resolve_job(
        project=project,
        session_id=req.session_id,
        job_id=job_id,
        agent_id=req.agent_id,
        prompt=req.prompt,
        images=req.images,
        task_id=req.task_id,
        task_inputs=req.task_inputs,
        raw_response_format=req.response_format,
        isolated=isolated,
    )
