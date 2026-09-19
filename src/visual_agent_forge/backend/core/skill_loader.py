"""
Visual Agent Forge - Skill Loader
=================================
Utility for loading and parsing SSKILL.md files.
Supports recursive directory scanning within a project's skills directory. Unlike agents, tasks and flows the file
name cannot be used as identifier, so skills assigned by exact or fuzzy name matching based on the YAML frontmatter
and/or file path.
"""

import unicodedata
from pathlib import Path
from typing import List
import yaml

from visual_agent_forge.backend.schemas.skills import SkillMD, SkillInfo


class SkillLoader:
    """Manages parsing, scanning, and loading of SKILL.md profiles directly from skills_dir."""

    @staticmethod
    def normalize_str(text: str) -> str:
        """Normalizes input strings (lowercase, stripped, ASCII diacritics removed)."""
        if not text:
            return ""
        text = text.lower().strip().strip('"').strip("'")
        return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("utf-8")

    @classmethod
    def load_from_file(cls, file_path: Path) -> SkillMD:
        """Reads a single SKILL.md file and parses YAML frontmatter + body instructions."""
        raw_text = file_path.read_text(encoding="utf-8")
        if not raw_text.startswith("---"):
            raise ValueError(f"Invalid SKILL.md format in {file_path}: Missing frontmatter")

        parts = raw_text.split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"Invalid SKILL.md structure in {file_path}")

        frontmatter = yaml.safe_load(parts[1]) or {}
        instructions = parts[2].strip()

        yaml_name = frontmatter.get("name")
        folder_name = file_path.parent.name
        skill_name = yaml_name or folder_name

        return SkillMD(
            name=skill_name,
            description=frontmatter.get("description", "No description provided."),
            instructions=instructions,
        )

    @classmethod
    def list_skills_in_project(cls, skills_dir: Path) -> List[SkillInfo]:
        """Scans the skills directory directly for all SKILL.md files."""
        if not skills_dir.exists():
            return []

        skills: List[SkillInfo] = []
        for file_path in sorted(skills_dir.rglob("SKILL.md")):
            try:
                skill_md = cls.load_from_file(file_path)
                skills.append(
                    SkillInfo(
                        name=skill_md.name,
                        file_path=str(file_path.relative_to(skills_dir)),
                        skill_md=skill_md,
                    )
                )
            except Exception as e:
                print(f"Warning: Could not parse skill profile at {file_path}: {e}")

        return skills

    @classmethod
    def get_available_skills(cls, skills_dir: Path) -> List[str]:
        """Generates list of available skill names."""
        skills = cls.list_skills_in_project(skills_dir)
        if not skills:
            return []

        names = []
        for s in skills:
            names.append(s.name)

        return names


    @classmethod
    def get_skills_summary(cls, skill_names: List[str], skills_dir: Path) -> List[str]:
        """Generates multi-line summaries of available skills formatted for inclusion in system prompts."""
        summaries = []
        for name in skill_names:
            s = cls.get_skill_by_name(name, skills_dir)
            if s:
                summary = (
                    f"- Name: {s.name}\n"
                    f"  Description: {s.skill_md.description}\n"
                    f"  Path: {s.file_path}"
                )
                summaries.append(summary)

        return summaries


    @classmethod
    def get_skill_by_name(cls, skill_name: str, skills_dir: Path) -> SkillInfo | None:
        """Returns a skill [SkillInfo] by exact or fuzzy name matching."""
        skills = cls.list_skills_in_project(skills_dir)
        norm_target = cls.normalize_str(skill_name)

        # 1. Direct / Exact Name & Folder Match
        for s in skills:
            norm_name = cls.normalize_str(s.name)
            norm_folder = cls.normalize_str(Path(s.file_path).parent.name)

            if norm_target in (norm_name, norm_folder):
                return s

        # 2. Substring / Prefix Match Fallback
        for s in skills:
            norm_name = cls.normalize_str(s.name)
            if norm_target.startswith(norm_name) or norm_name.startswith(norm_target):
                return s

        return None


    @classmethod
    def load_skill_profile(cls, skill_name: str, skills_dir: Path) -> str:
        """Loads specific skill instructions; used by tool subsystem."""
        skill = cls.get_skill_by_name(skill_name, skills_dir)

        if not skill:
            return f"Error: Skill profile '{skill_name}' was not found in: {skills_dir}"

        return f"Loaded Skill Profile [{skill.name}]:\n\n{skill.skill_md.instructions}"
