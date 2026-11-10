"""Tasks for the chat: the list with their inputs, and a task's prompt with
the user's inputs (rendered like in a flow step, plus a line on the
expected output format)."""

import json

from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.core import task_loader
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt
from visual_agent_forge.backend.schemas.task_files import TaskConfig
from visual_agent_forge.schemas.tasks import (
    TaskPromptRequest,
    TaskPromptResponse,
    TaskSummary,
    TaskSummaryListResponse,
)

router = APIRouter()

FORMAT_NAMES = {"json": "JSON", "yaml": "YAML", "markdown": "Markdown", "csv": "CSV", "xml": "XML"}


def format_note(task: TaskConfig) -> str:
    """The flow step enforces the output format; in the chat it is asked for."""
    name = FORMAT_NAMES.get(task.output_format)
    if not name:
        return ""
    if task.output_schema and task.output_format == "json":
        schema = json.dumps(task.output_schema, indent=2, ensure_ascii=False)
        return f"\n\nAnswer as JSON matching this schema:\n```json\n{schema}\n```"
    return f"\n\nAnswer as {name}."


@router.get("", response_model=TaskSummaryListResponse, summary="Tasks with their inputs")
def list_tasks(project: CurrentProject) -> TaskSummaryListResponse:
    return TaskSummaryListResponse(tasks=[
        TaskSummary(
            task_id=info.task_id,
            name=info.config.name,
            file_name=info.file_name,
            description=info.config.description or "",
            input_variables=[str(v) for v in info.config.input_variables],
            output_format=info.config.output_format,
            builtin=info.builtin or task_loader.is_builtin(info.task_id),
            overridden=not info.builtin and task_loader.is_builtin(info.task_id),
        )
        for info in task_loader.list_tasks(project.tasks_dir)
    ])


@router.post(
    "/{task_id:path}/prompt",
    response_model=TaskPromptResponse,
    summary="A task's prompt with inputs, for the chat",
)
def task_prompt(task_id: str, request: TaskPromptRequest, project: CurrentProject) -> TaskPromptResponse:
    try:
        task = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, task_id))
    except FileNotFoundError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err
    missing = [v for v in task.input_variables if not str(request.inputs.get(v, "")).strip()]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Missing input(s): {', '.join(missing)}",
        )
    try:
        # The person's own chat input: their text, no frames
        prompt = render_task_prompt(task, request.inputs, frame_inputs=False)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    return TaskPromptResponse(prompt=prompt.strip() + format_note(task))
