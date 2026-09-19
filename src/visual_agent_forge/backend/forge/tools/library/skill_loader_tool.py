# backend/skills/skill_loader_tool.py
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.skill_loader import SkillLoader
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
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

@ollama_tool(
    name="load_skill_resource",
    description=(
        "Loads a specific reference file, template, schema, or example asset "
        "associated with an active or available SKILL.md profile."
    ),
)
def load_skill_resource(
    _project: ProjectContext,
    skill_name: Annotated[
        str,
        Field(description="The exact or fuzzy name of the skill profile (e.g. 'image_analyzer')"),
    ],
    resource_path: Annotated[
        str,
        Field(
            description=(
                "Relative path to the resource file inside the skill directory "
                "(e.g., 'templates/report_template.json' or 'references/guide.md')"
            )
        ),
    ],
) -> str:
    """Ollama tool adapter for retrieving auxiliary skill assets on demand."""

    skills_dir = Path(_project.skills_dir).resolve()

    return SkillLoader.load_skill_resource(
        skill_name=skill_name,
        resource_path=resource_path,
        skills_dir=skills_dir,
    )