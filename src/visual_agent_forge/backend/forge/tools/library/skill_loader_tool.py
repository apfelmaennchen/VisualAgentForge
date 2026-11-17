"""
Visual Agent Forge - Skill Tools
================================
Let an agent load its SKILL.md profiles and their files on demand.
Only skills assigned to the agent (frontmatter `skills`, '*' = all) can be
loaded; the list is passed in by the agent factory as `_allowed_skills`.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext


@ollama_tool(
    category=ToolCategory.AGENT,
    name="load_skill_profile",
    in_flows=False,
    flow_note="Skills are instructions for a model: use an agent step whose agent has the skill.",
    description="Loads the instructions of one of your skills (see 'Available skills') and lists its files.",
)
def load_skill_profile(
    _project: ProjectContext,
    skill_name: Annotated[str, Field(description="Skill name as listed under 'Available skills'")],
    _allowed_skills: list[str] | None = None,
    _preloaded_skills: list[str] | None = None,
) -> str:
    preloaded = {str(name).strip().lower() for name in (_preloaded_skills or [])}
    if str(skill_name or "").strip().lower() in preloaded:
        # Its instructions are in the system prompt already: loading them
        # again only fills the context (a model loaded four preloaded
        # skills 25 times in one build, until the context ran out)
        return (f"The skill '{skill_name}' is already in your system prompt (section 'Your skills'): "
                "follow it from there, do not load it again. Its files: load_skill_resource.")
    return skill_loader.load_skill_profile(
        skill_name=skill_name,
        skills_dir=Path(_project.skills_dir).resolve(),
        allowed=_allowed_skills,
    )


@ollama_tool(
    category=ToolCategory.AGENT,
    name="load_skill_resource",
    in_flows=False,
    flow_note="Skills are instructions for a model: use an agent step whose agent has the skill.",
    description=(
        "Reads one file of a skill (template, reference, schema, example) as listed by "
        "load_skill_profile. A long Markdown file comes as its outline (headings with their size): "
        "then load the section that answers."
    ),
)
def load_skill_resource(
    _project: ProjectContext,
    skill_name: Annotated[str, Field(description="Skill name, e.g. 'tabular_file_operations'")],
    resource_path: Annotated[
        str,
        Field(description="Path inside the skill folder, e.g. 'templates/report.json'"),
    ],
    section: Annotated[
        str | None,
        Field(default=None, description="A heading of the file, as its outline lists it: only that "
                                        "section, with its sub-sections"),
    ] = None,
    _allowed_skills: list[str] | None = None,
) -> str:
    return skill_loader.load_skill_resource(
        skill_name=skill_name,
        resource_path=resource_path,
        skills_dir=Path(_project.skills_dir).resolve(),
        allowed=_allowed_skills,
        section=section,
    )
