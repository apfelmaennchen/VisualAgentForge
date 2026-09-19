"""
Visual Agent Forge - Skill Loader
=================================
Utility for loading and parsing SKILL.md profiles and auxiliary skill resources.
Supports recursive directory scanning, resource discovery, and on-demand template loading.
"""

import unicodedata
from pathlib import Path
from typing import List
import yaml

from visual_agent_forge.backend.schemas.skills import SkillMD, SkillInfo


class SkillLoader:
    """Manages parsing, scanning, and loading of SKILL.md profiles and reference assets."""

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
        return [s.name for s in skills] if skills else []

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
    def list_skill_resources(cls, skill_folder: Path) -> List[str]:
        """Scans the skill directory for auxiliary files (templates, references, schemas)."""
        if not skill_folder.exists() or not skill_folder.is_dir():
            return []

        resources: List[str] = []
        for file_path in sorted(skill_folder.rglob("*")):
            if file_path.is_file() and file_path.name != "SKILL.md":
                # Exclude hidden files, caches, and pycache
                if any(part.startswith(".") or part == "__pycache__" for part in file_path.parts):
                    continue
                resources.append(str(file_path.relative_to(skill_folder)))

        return resources

    @classmethod
    def load_skill_profile(cls, skill_name: str, skills_dir: Path) -> str:
        """Loads core skill instructions and appends an index of available auxiliary resources."""
        skill = cls.get_skill_by_name(skill_name, skills_dir)

        if not skill:
            return f"Error: Skill profile '{skill_name}' was not found in: {skills_dir}"

        skill_folder = (skills_dir / skill.file_path).parent.resolve()
        resources = cls.list_skill_resources(skill_folder)

        output = f"Loaded Skill Profile [{skill.name}]:\n\n{skill.skill_md.instructions}"

        if resources:
            resource_list = "\n".join(f"  - {r}" for r in resources)
            output += (
                f"\n\n---\n"
                f"Available Reference Files & Templates in this skill:\n"
                f"{resource_list}\n\n"
                f"Use the `load_skill_resource` tool with `skill_name='{skill.name}'` "
                f"and `resource_path='<relative_path>'` to inspect any of these assets."
            )

        return output

    @classmethod
    def load_skill_resource(cls, skill_name: str, resource_path: str, skills_dir: Path) -> str:
        """Loads a specific reference file or template from within a skill's directory safely."""
        skill = cls.get_skill_by_name(skill_name, skills_dir)
        if not skill:
            return f"Error: Skill profile '{skill_name}' was not found."

        skill_folder = (skills_dir / skill.file_path).parent.resolve()
        target_path = (skill_folder / resource_path.strip().lstrip("/\\")).resolve()

        # Security check: Prevent path traversal outside the skill's root directory
        try:
            target_path.relative_to(skill_folder)
        except ValueError:
            return f"Error: Security violation - Path '{resource_path}' attempts to leave skill directory."

        if not target_path.is_file():
            return f"Error: Resource '{resource_path}' not found in skill profile '{skill.name}'."

        try:
            content = target_path.read_text(encoding="utf-8")
            return f"Loaded Skill Resource [{skill.name} -> {resource_path}]:\n\n{content}"
        except Exception as e:
            return f"Error reading resource '{resource_path}': {str(e)}"