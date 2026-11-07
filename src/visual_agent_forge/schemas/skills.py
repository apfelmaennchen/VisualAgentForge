"""
Visual Agent Forge - Skill contracts
====================================
What the skill list (GET /api/v1/skills) tells the UI about each skill: enough
to choose skills for an agent without opening the SKILL.md files.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

PREVIEW_CHARS = 800


class SkillSummary(BaseModel):
    name: str
    file_path: str = Field(..., description="SKILL.md, relative to the skills folder")
    description: str = "No description provided."
    tags: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list, description="Tools the skill's instructions use")
    version: str = "1.0.0"
    builtin: bool = Field(default=False, description="Shipped with VAF (not in the project's skills/)")
    preview: str = Field(default="", description=f"The start of the instructions (up to {PREVIEW_CHARS} characters)")
    instructions_tokens: int = Field(
        default=0, description="Estimated tokens of the whole instructions: what `preload_skills` puts "
        "into an agent's system prompt instead of the summary")


class SkillSummaryListResponse(BaseModel):
    skills: list[SkillSummary]


def preview(instructions: str) -> str:
    text = (instructions or "").strip()
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS].rstrip() + " …"


class SkillFile(BaseModel):
    """A skill's SKILL.md as text, for the skill inspector."""

    name: str
    file_path: str = Field(..., description="SKILL.md, relative to the skills folder "
                           "(for a built-in skill: inside VAF, not the project)")
    builtin: bool = False
    content: str
