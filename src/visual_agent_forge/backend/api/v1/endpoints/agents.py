"""Agents of the current project: their ids and one agent's parsed config."""

from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.schemas.agents import AgentInfo, AgentNameResponse

router = APIRouter()


@router.get("", response_model=AgentNameResponse, summary="Ids of the project's agents")
def get_agent_names_endpoint(project: CurrentProject) -> AgentNameResponse:
    names = agent_loader.agent_ids(project.agents_dir)
    return AgentNameResponse(agents=names, count=len(names))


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
