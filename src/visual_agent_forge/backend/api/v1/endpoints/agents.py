"""Agents of the current project (its own and the built-in ones): their
ids, one agent's file and its parsed config."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, status

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.schemas.agents import AgentFile, AgentInfo, AgentNameResponse

router = APIRouter()


@router.get("", response_model=AgentNameResponse, summary="Ids of the project's agents")
def get_agent_names_endpoint(project: CurrentProject) -> AgentNameResponse:
    names = agent_loader.agent_ids(project.agents_dir)
    return AgentNameResponse(agents=names, count=len(names), builtin=agent_loader.builtin_agent_ids())


@router.get("/{agent_id}/file", response_model=AgentFile, summary="One agent's file as text")
def get_agent_text(agent_id: str, project: CurrentProject) -> AgentFile:
    """For the inspector: the project's file, else the built-in one."""
    try:
        clean_id, path = agent_loader.agent_file(project, agent_id)
    except FileNotFoundError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err
    builtin = agent_loader.is_builtin(clean_id)
    own = path.parent.resolve() == Path(project.agents_dir).resolve()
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
