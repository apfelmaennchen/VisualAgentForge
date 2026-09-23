"""
Visual Agent Forge - Skill Loader
=================================
Loads SKILL.md profiles (YAML frontmatter + instructions) and the files
that belong to a skill (templates, references, examples).

- Skills live in skills/<folder>/SKILL.md; the name is the frontmatter
  `name` or the folder name.
- Lookup is exact (name or folder, case and accents ignored), with a
  prefix fallback only when it is unambiguous.
- Resource files are read only from inside their skill folder (paths are
  resolved, so '..' and symlinks cannot leave it), as text, with a size
  limit.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import yaml

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.skills import SkillInfo, SkillMD

MAX_RESOURCE_CHARS = 60_000
MIN_FUZZY_LENGTH = 3

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)


class SkillNotFoundError(LookupError):
    pass


class SkillLoader:
    """Parsing, lookup and loading of SKILL.md profiles and their files."""

    @staticmethod
    def normalize_str(text: str) -> str:
        """Lower case, trimmed, quotes and accents removed ("Öko " -> "oko")."""
        if not text:
            return ""
        text = text.lower().strip().strip('"').strip("'")
        return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("utf-8")

    @classmethod
    def load_from_file(cls, file_path: Path) -> SkillMD:
        """Parses one SKILL.md file."""
        raw_text = file_path.read_text(encoding="utf-8")
        match = _FRONTMATTER.match(raw_text)
        if not match:
            raise ValueError(f"{file_path}: missing YAML frontmatter (--- ... ---).")
        frontmatter = yaml.safe_load(match.group(1)) or {}
        if not isinstance(frontmatter, dict):
            raise ValueError(f"{file_path}: frontmatter must be a mapping.")

        def str_list(value: object) -> list[str]:
            return [str(v) for v in value] if isinstance(value, list) else []

        return SkillMD(
            name=str(frontmatter.get("name") or file_path.parent.name),
            description=str(frontmatter.get("description") or "No description provided."),
            tools=str_list(frontmatter.get("tools")),
            tags=str_list(frontmatter.get("tags")),
            version=str(frontmatter.get("version") or "1.0.0"),
            instructions=match.group(2).strip(),
        )

    @classmethod
    def list_skills_in_project(cls, skills_dir: Path) -> list[SkillInfo]:
        """All parseable SKILL.md files below skills_dir (broken ones are logged)."""
        if not skills_dir.exists():
            return []
        skills: list[SkillInfo] = []
        for file_path in sorted(skills_dir.rglob("SKILL.md")):
            try:
                skill_md = cls.load_from_file(file_path)
            except Exception as exc:
                logger.warning(f"Skipping skill profile {file_path}: {exc}")
                continue
            skills.append(
                SkillInfo(
                    name=skill_md.name,
                    file_path=str(file_path.relative_to(skills_dir)),
                    skill_md=skill_md,
                )
            )
        return skills

    @classmethod
    def get_available_skills(cls, skills_dir: Path) -> list[str]:
        return [s.name for s in cls.list_skills_in_project(skills_dir)]

    @classmethod
    def get_skills_summary(cls, skill_names: list[str], skills_dir: Path) -> list[str]:
        """Summaries of the given skills for the system prompt."""
        summaries = []
        for name in skill_names:
            skill = cls.get_skill_by_name(name, skills_dir)
            if skill:
                summaries.append(
                    f"- Name: {skill.name}\n"
                    f"  Description: {skill.skill_md.description}\n"
                    f"  Path: {skill.file_path}"
                )
        return summaries

    @classmethod
    def _keys(cls, skill: SkillInfo) -> set[str]:
        return {cls.normalize_str(skill.name), cls.normalize_str(Path(skill.file_path).parent.name)}

    @classmethod
    def get_skill_by_name(cls, skill_name: str, skills_dir: Path) -> SkillInfo | None:
        """Exact match on name or folder; otherwise a prefix match if exactly
        one skill fits (so "tabular" finds "tabular_file_operations", but
        "t" or an empty name find nothing)."""
        target = cls.normalize_str(skill_name)
        if not target:
            return None
        skills = cls.list_skills_in_project(skills_dir)
        for skill in skills:
            if target in cls._keys(skill):
                return skill
        if len(target) < MIN_FUZZY_LENGTH:
            return None
        candidates = [
            s for s in skills
            if any(key.startswith(target) or target.startswith(key) for key in cls._keys(s) if key)
        ]
        return candidates[0] if len(candidates) == 1 else None

    @classmethod
    def is_allowed(cls, skill: SkillInfo, allowed: list[str] | None) -> bool:
        """None = no restriction; otherwise the skill's name or folder must
        be listed (or '*')."""
        if allowed is None:
            return True
        names = {cls.normalize_str(a) for a in allowed}
        return "*" in names or bool(names & cls._keys(skill))

    @classmethod
    def list_skill_resources(cls, skill_folder: Path) -> list[str]:
        """Files of a skill folder besides SKILL.md (hidden files and caches excluded)."""
        if not skill_folder.is_dir():
            return []
        resources = []
        for file_path in sorted(skill_folder.rglob("*")):
            relative = file_path.relative_to(skill_folder)
            if not file_path.is_file() or file_path.name == "SKILL.md":
                continue
            if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                continue
            resources.append(relative.as_posix())
        return resources

    @classmethod
    def _find(cls, skill_name: str, skills_dir: Path, allowed: list[str] | None) -> SkillInfo:
        skill = cls.get_skill_by_name(skill_name, skills_dir)
        if skill is None or not cls.is_allowed(skill, allowed):
            available = [
                s.name for s in cls.list_skills_in_project(skills_dir) if cls.is_allowed(s, allowed)
            ]
            raise SkillNotFoundError(
                f"Skill '{skill_name}' is not available. "
                + (f"Available: {', '.join(available)}." if available else "This agent has no skills.")
            )
        return skill

    @classmethod
    def load_skill_profile(
        cls, skill_name: str, skills_dir: Path, allowed: list[str] | None = None
    ) -> str:
        """Instructions of a skill plus the list of its resource files."""
        skill = cls._find(skill_name, skills_dir, allowed)
        skill_folder = (skills_dir / skill.file_path).parent.resolve()
        resources = cls.list_skill_resources(skill_folder)

        output = f"Loaded Skill Profile [{skill.name}]:\n\n{skill.skill_md.instructions}"
        if resources:
            listing = "\n".join(f"  - {r}" for r in resources)
            output += (
                "\n\n---\n"
                f"Files in this skill:\n{listing}\n\n"
                f"Use `load_skill_resource` with skill_name='{skill.name}' and "
                "resource_path='<path>' to read one of them."
            )
        return output

    @classmethod
    def load_skill_resource(
        cls, skill_name: str, resource_path: str, skills_dir: Path, allowed: list[str] | None = None
    ) -> str:
        """One text file from a skill folder."""
        skill = cls._find(skill_name, skills_dir, allowed)
        skill_folder = (skills_dir / skill.file_path).parent.resolve()
        target = (skill_folder / str(resource_path or "").strip().lstrip("/\\")).resolve()
        if not target.is_relative_to(skill_folder) or target == skill_folder:
            raise PermissionError(f"'{resource_path}' is not a file of skill '{skill.name}'.")
        if not target.is_file():
            files = cls.list_skill_resources(skill_folder)
            raise FileNotFoundError(
                f"'{resource_path}' not found in skill '{skill.name}'. "
                + (f"Files: {', '.join(files)}." if files else "The skill has no extra files.")
            )
        raw = target.read_bytes()
        if b"\x00" in raw[:4096]:
            raise ValueError(f"'{resource_path}' is a binary file and cannot be shown as text.")
        content = raw.decode("utf-8", errors="replace")
        if len(content) > MAX_RESOURCE_CHARS:
            content = content[:MAX_RESOURCE_CHARS] + f"\n... [truncated after {MAX_RESOURCE_CHARS:,} characters]"
        return f"Loaded Skill Resource [{skill.name} -> {resource_path}]:\n\n{content}"
