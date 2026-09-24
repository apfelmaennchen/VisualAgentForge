# backend/api/skills.py
from pathlib import Path
from fastapi import APIRouter, HTTPException, Query, Depends

from visual_agent_forge.backend.core.skill_loader import SkillLoader
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.schemas.skills import SkillInfo
from visual_agent_forge.schemas.skills import SkillFile, SkillSummary, SkillSummaryListResponse, preview

router = APIRouter()

@router.get(
    "",
    response_model=SkillSummaryListResponse,
    summary="Get available skills",
    description="The project's skills and the built-in ones, with description, tags, tools and "
    "the start of their instructions.",
)
def get_available_skills(project: CurrentProject) -> SkillSummaryListResponse:
    skills = SkillLoader.list_skills_in_project(Path(project.skills_dir))
    return SkillSummaryListResponse(skills=[
        SkillSummary(
            name=skill.name,
            file_path=skill.file_path,
            description=skill.skill_md.description,
            tags=skill.skill_md.tags,
            tools=skill.skill_md.tools,
            version=skill.skill_md.version,
            builtin=skill.builtin,
            preview=preview(skill.skill_md.instructions),
        )
        for skill in skills
    ])

@router.get(
    "/{skill_name}/file",
    response_model=SkillFile,
    summary="The SKILL.md of a skill as text",
    description="For editing: project skills and built-in ones (a built-in skill is saved as a "
    "project copy, which then replaces it).",
)
def get_skill_file(skill_name: str, project: CurrentProject) -> SkillFile:
    skills_dir = Path(project.skills_dir)
    skill = SkillLoader.get_skill_by_name(skill_name, skills_dir)
    # Exact names only: a new skill "tab" must not open "tabular_file_operations"
    if not skill or not SkillLoader.is_named(skill, skill_name):
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' not found")
    path = SkillLoader.skill_folder(skill, skills_dir) / "SKILL.md"
    return SkillFile(name=skill.name, file_path=skill.file_path, builtin=skill.builtin,
                     content=path.read_text(encoding="utf-8"))


@router.get(
    "/{skill_name}",
    response_model=SkillInfo,
    summary="Load details of a specific skill",
)
def get_agent_detail(
    skill_name: str,
    project: CurrentProject,
):
    """Returns details of a specific skill."""
    skills_dir = Path(project.skills_dir)
    skill = SkillLoader.get_skill_by_name(skill_name, skills_dir)

    if skill:
        return skill
    else:
        raise HTTPException(status_code=404, detail="Skill not found")

