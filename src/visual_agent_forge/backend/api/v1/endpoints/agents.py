from pathlib import Path
from typing import Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status

from visual_agent_forge.backend.core.agent_loader import AgentLoader
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.schemas.agents import AgentConfig, AgentInfo, AgentNameResponse
from visual_agent_forge.config import settings

router = APIRouter()

@router.get(
    "",
    response_model=AgentNameResponse,
    summary="Get a list of available agent ids",
    description="Returns a list of available agent ids (e.g. 'master_gui_agent').",
)
def get_agent_names_endpoint(project: CurrentProject):
    """Returns a list of available agent ids (e.g. 'master_gui_agent')."""
    project_dir = Path(project.path)
    names = AgentLoader.get_agent_names_in_project(project_dir)
    return AgentNameResponse(agents=names, count=len(names))


@router.get("/{agent_id:path}",
    response_model=AgentConfig,
    summary="Get the full agent config.",
    description="Returns the full config of an agent based on it's id.",
)
async def get_agent_config(
    agent_id: str,
    project: CurrentProject,
):
    """Fetches the full config of an agent."""
    project_dir = Path(project.path)
    clean_agent_id = (
        agent_id[:-3] if agent_id.endswith(".md") else agent_id
    )
    agents_dir = project.get("agents_dir") or (project_dir / settings.AGENTS_DIRNAME)
    agent_file_path = agents_dir / f"{clean_agent_id}.md"

    agent = AgentLoader.load_from_file(agent_file_path)

    return agent



