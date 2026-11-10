"""Agents of the current project (its own and the built-in ones): their
ids, one agent's file and its parsed config."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.schemas.agents import (
    AgentContextCost,
    AgentContextRequest,
    AgentFile,
    AgentInfo,
    AgentNameResponse,
    SystemPromptPreview,
    SystemPromptRequest,
)

router = APIRouter()


@router.get("", response_model=AgentNameResponse, summary="Ids of the project's agents")
def get_agent_names_endpoint(project: CurrentProject) -> AgentNameResponse:
    names = agent_loader.agent_ids(project.agents_dir)
    return AgentNameResponse(agents=names, count=len(names), builtin=agent_loader.builtin_agent_ids())


@router.post("/context", response_model=AgentContextCost,
             summary="What an agent fills before the first question, counted by its model")
def measure_agent_context(request: AgentContextRequest, project: CurrentProject) -> AgentContextCost:
    """Three short calls of the agent's model (a few seconds, the model is
    loaded): system prompt, skills and tools as the model counts them."""
    from pydantic import ValidationError

    from visual_agent_forge.backend.services import agent_context, job_service

    try:
        agent = agent_context.parse(request.content)
    except (ValueError, ValidationError) as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err)) from err
    from visual_agent_forge.schemas.models import CLOUD_SETTING, cloud_allowed, is_cloud_model

    if is_cloud_model(agent.model) and not cloud_allowed(project.get_env(CLOUD_SETTING)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"{agent.model} is a cloud model and this project does not allow them "
                            f"({CLOUD_SETTING}=true in its .env); measuring would send the prompt there.")
    try:
        return agent_context.measure(project, agent)
    except Exception as err:  # Ollama unreachable, model missing, ...
        detail = job_service.explain_error(err) or f"{agent.model} could not count: {err}"
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from err


@router.post("/system-prompt", response_model=SystemPromptPreview,
             summary="The system prompt as a run sends it, and what VAF adds to the file")
def preview_system_prompt(request: SystemPromptRequest, project: CurrentProject) -> SystemPromptPreview:
    """Built by the same code as a run (no model call): the agent file's
    text with the skills and rules VAF adds, each addition with its reason."""
    from pydantic import ValidationError

    from visual_agent_forge.backend.services import agent_context

    try:
        agent = agent_context.parse(request.content)
        return agent_context.system_prompt_preview(project, agent, task=request.task)
    except (ValueError, ValidationError) as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err)) from err


@router.get("/{agent_id}/file", response_model=AgentFile, summary="One agent's file as text")
def get_agent_text(agent_id: str, project: CurrentProject) -> AgentFile:
    """For the inspector: the project's file, else the built-in one."""
    try:
        clean_id, path = agent_loader.agent_file(project, agent_id)
    except FileNotFoundError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err
    builtin = agent_loader.is_builtin(clean_id)
    # The project's file, also in a sub-folder of agents/
    own = Path(project.agents_dir).resolve() in path.resolve().parents
    return AgentFile(agent_id=clean_id, content=path.read_text(encoding="utf-8"),
                     builtin=builtin, overridden=builtin and own)


@router.get("/{agent_id:path}", response_model=AgentInfo, summary="One agent's parsed config")
def get_agent_config(agent_id: str, project: CurrentProject) -> AgentInfo:
    try:
        _, path = agent_loader.agent_file(project, agent_id)
    except FileNotFoundError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err
    try:
        return AgentInfo(**agent_loader.load_from_file(path).model_dump())
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
