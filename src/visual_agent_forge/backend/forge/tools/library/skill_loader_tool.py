# backend/skills/skill_loader_tool.py
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.skill_loader import SkillLoader
from visual_agent_forge.backend.forge.tools import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext


@ollama_tool(
    name="load_skill_profile",
    description="Loads specialized agent instructions and knowledge from a SKILL.md profile.",
)
def load_skill_profile(
    _project: ProjectContext,
    skill_name: Annotated[
        str,
        Field(description="The exact profile name as listed under available profiles"),
    ],
) -> str:
    """Ollama tool adapter delegating execution to SkillLoader."""

    skills_dir = Path(_project.skills_dir).resolve()

    return SkillLoader.load_skill_profile(skill_name=skill_name, skills_dir=skills_dir)