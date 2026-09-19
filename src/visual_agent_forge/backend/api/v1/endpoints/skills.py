# backend/api/skills.py
from pathlib import Path
from typing import List
from fastapi import APIRouter, HTTPException, Query, Depends

from visual_agent_forge.backend.core.skill_loader import SkillLoader
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.schemas.skills import SkillInfo, SkillInfoListResponse, \
    SkillInfoResponse

router = APIRouter()

@router.get(
    "",
    response_model=SkillInfoListResponse,
    summary="Get available skills",
    description="Returns a list of available skill names",
)
def get_available_skills(
    project: CurrentProject,
):
    """Returns a list of available skill names."""
    skills_dir = Path(project.skills_dir)
    skills = SkillLoader.list_skills_in_project(skills_dir)
    result: dict[str, list[SkillInfoResponse]] = {"skills": []}
    for skill in skills:
        skill_info = SkillInfoResponse(
            name=skill.name,
            file_path=skill.file_path,
            description=skill.skill_md.description,
        )
        result["skills"].append(skill_info)
    return result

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

