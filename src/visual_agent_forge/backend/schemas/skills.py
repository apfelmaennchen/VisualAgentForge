from pydantic import BaseModel, Field
from typing import List

class SkillMD(BaseModel):
    """ SKILL.md schema """
    name: str = Field(..., description="Display or profile name of the skill")
    description: str = Field(default="No description provided.", description="Brief summary of what the skill provides")
    tools: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    version: str = "1.0.0"
    resources_dir: str | None = Field(
        default=None,
        description="Sub-folder holding the skill's files, if not the skill folder itself "
        "(the built-in vaf_help skill serves the docs/ pages from here)",
    )
    instructions: str = Field(..., description="Full instruction content from SKILL.md body")


class SkillInfo(BaseModel):
    """ Skill info schema including metadata for SKILL.md """
    name: str = Field(..., description="Normalized name or identifier")
    file_path: str = Field(..., description="Path of SKILL.md, relative to the skills folder")
    skill_md: SkillMD = Field(..., description="Parsed skill configuration")
    builtin: bool = Field(default=False, description="Shipped with VAF (not in the project's skills/)")


class SkillInfoResponse(BaseModel):
    """ For the API we only deliver the description instead of the full SKILL.md """
    name: str = Field(..., description="Normalized name or identifier")
    file_path: str = Field(..., description="Absolute path to the skill file")
    description: str = Field(default="No description provided.", description="Brief summary of what the skill provides")


class SkillInfoListResponse(BaseModel):
    skills: List[SkillInfoResponse]