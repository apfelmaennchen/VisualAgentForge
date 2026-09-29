"""
Visual Agent Forge - Skill Loader
=================================
Loads SKILL.md profiles (YAML frontmatter + instructions) and the files
that belong to a skill (templates, references, examples). Module
functions (imported as `skill_loader`): nothing here keeps state.

- Skills live in skills/<folder>/SKILL.md; the name is the frontmatter
  `name` or the folder name.
- Lookup is exact (name or folder, case and accents ignored), with a
  prefix fallback only when it is unambiguous.
- Resource files are read only from inside their skill folder (paths are
  resolved, so '..' and symlinks cannot leave it), as text, with a size
  limit. A skill may keep its files in a sub-folder (`resources_dir`).
- Built-in skills ship with VAF (BUILTIN_SKILLS_DIR) and are offered in
  every project next to its own skills; a project skill with the same name
  wins. They always match the installed version, e.g. `vaf_help`, whose
  files are the docs/ pages: packaged into the wheel, read from the
  repository's docs/ when running from a source checkout.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.skill_files import SkillInfo, SkillMD
from visual_agent_forge.config import PACKAGE_DIR

MAX_RESOURCE_CHARS = 60_000
MIN_FUZZY_LENGTH = 3
BUILTIN_SKILLS_DIR = PACKAGE_DIR / "builtin_skills"
# A source checkout (src/visual_agent_forge -> repository root with pyproject.toml)
_REPO_ROOT = PACKAGE_DIR.parents[1]
# Not text: listed nowhere, never loaded
_BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip"}


class SkillNotFoundError(LookupError):
    """The skill does not exist or the agent may not load it."""


def normalize_str(text: str) -> str:
    """Lower case, trimmed, quotes and accents removed ("Öko " -> "oko")."""
    if not text:
        return ""
    text = text.lower().strip().strip('"').strip("'")
    return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("utf-8")


def load_from_file(file_path: Path) -> SkillMD:
    """Parses one SKILL.md file."""
    frontmatter, instructions = read_frontmatter(file_path)

    def str_list(value: object) -> list[str]:
        return [str(v) for v in value] if isinstance(value, list) else []

    return SkillMD(
        name=str(frontmatter.get("name") or file_path.parent.name),
        description=str(frontmatter.get("description") or "No description provided."),
        tools=str_list(frontmatter.get("tools")),
        agents=str_list(frontmatter.get("agents")),
        tags=str_list(frontmatter.get("tags")),
        version=str(frontmatter.get("version") or "1.0.0"),
        resources_dir=str(frontmatter["resources_dir"]) if frontmatter.get("resources_dir") else None,
        instructions=instructions.strip(),
    )


def _scan(root: Path, builtin: bool) -> list[SkillInfo]:
    if not root.exists():
        return []
    skills: list[SkillInfo] = []
    for file_path in sorted(root.rglob("SKILL.md")):
        try:
            skill_md = load_from_file(file_path)
        except Exception as exc:
            logger.warning(f"Skipping skill profile {file_path}: {exc}")
            continue
        skills.append(
            SkillInfo(
                name=skill_md.name,
                file_path=file_path.relative_to(root).as_posix(),
                skill_md=skill_md,
                builtin=builtin,
            )
        )
    return skills


def list_skills_in_project(skills_dir: Path) -> list[SkillInfo]:
    """The project's skills (parseable SKILL.md files below skills_dir;
    broken ones are logged) plus the built-in skills it does not override."""
    skills = _scan(skills_dir, builtin=False)
    taken = set().union(*(_keys(s) for s in skills)) if skills else set()
    skills += [s for s in _scan(BUILTIN_SKILLS_DIR, builtin=True) if not _keys(s) & taken]
    return skills


def skill_folder(skill: SkillInfo, skills_dir: Path) -> Path:
    root = BUILTIN_SKILLS_DIR if skill.builtin else skills_dir
    return (root / skill.file_path).parent.resolve()


def resource_root(skill: SkillInfo, skills_dir: Path) -> Path:
    """Where the skill's files are: its folder, or its resources_dir."""
    folder = skill_folder(skill, skills_dir)
    sub = skill.skill_md.resources_dir
    if not sub:
        return folder
    root = (folder / sub).resolve()
    if not root.is_dir() and skill.builtin and (_REPO_ROOT / "pyproject.toml").is_file():
        root = (_REPO_ROOT / sub).resolve()  # source checkout: the repository's folder
    return root


def get_available_skills(skills_dir: Path) -> list[str]:
    return [s.name for s in list_skills_in_project(skills_dir)]


def get_skills_summary(skill_names: list[str], skills_dir: Path) -> list[str]:
    """Summaries of the given skills for the system prompt."""
    summaries = []
    for name in skill_names:
        skill = get_skill_by_name(name, skills_dir)
        if skill:
            summaries.append(
                f"- Name: {skill.name}\n"
                f"  Description: {skill.skill_md.description}\n"
                f"  Path: {skill.file_path}"
            )
    return summaries


def _keys(skill: SkillInfo) -> set[str]:
    return {normalize_str(skill.name), normalize_str(Path(skill.file_path).parent.name)}


def is_named(skill: SkillInfo, name: str) -> bool:
    """Exactly this skill (name or folder), not a prefix match."""
    return normalize_str(name) in _keys(skill)


def get_skill_by_name(skill_name: str, skills_dir: Path) -> SkillInfo | None:
    """Exact match on name or folder; otherwise a prefix match if exactly
    one skill fits (so "tabular" finds "tabular_file_operations", but
    "t" or an empty name find nothing)."""
    target = normalize_str(skill_name)
    if not target:
        return None
    skills = list_skills_in_project(skills_dir)
    for skill in skills:
        if target in _keys(skill):
            return skill
    if len(target) < MIN_FUZZY_LENGTH:
        return None
    candidates = [
        s for s in skills
        if any(key.startswith(target) or target.startswith(key) for key in _keys(s) if key)
    ]
    return candidates[0] if len(candidates) == 1 else None


def is_allowed(skill: SkillInfo, allowed: list[str] | None) -> bool:
    """None = no restriction; otherwise the skill's name or folder must
    be listed (or '*')."""
    if allowed is None:
        return True
    names = {normalize_str(a) for a in allowed}
    return "*" in names or bool(names & _keys(skill))


def list_skill_resources(skill_folder: Path) -> list[str]:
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
        if file_path.suffix.lower() in _BINARY_SUFFIXES:
            continue
        resources.append(relative.as_posix())
    return resources


def _find(skill_name: str, skills_dir: Path, allowed: list[str] | None) -> SkillInfo:
    skill = get_skill_by_name(skill_name, skills_dir)
    if skill is None or not is_allowed(skill, allowed):
        available = [
            s.name for s in list_skills_in_project(skills_dir) if is_allowed(s, allowed)
        ]
        raise SkillNotFoundError(
            f"Skill '{skill_name}' is not available. "
            + (f"Available: {', '.join(available)}." if available else "This agent has no skills.")
        )
    return skill


def load_skill_profile(
    skill_name: str, skills_dir: Path, allowed: list[str] | None = None
) -> str:
    """Instructions of a skill plus the list of its resource files."""
    skill = _find(skill_name, skills_dir, allowed)
    resources = list_skill_resources(resource_root(skill, skills_dir))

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


def load_skill_resource(
    skill_name: str, resource_path: str, skills_dir: Path, allowed: list[str] | None = None
) -> str:
    """One text file from a skill folder."""
    skill = _find(skill_name, skills_dir, allowed)
    skill_folder = resource_root(skill, skills_dir)
    target = (skill_folder / str(resource_path or "").strip().lstrip("/\\")).resolve()
    if not target.is_relative_to(skill_folder) or target == skill_folder:
        raise PermissionError(f"'{resource_path}' is not a file of skill '{skill.name}'.")
    if not target.is_file():
        files = list_skill_resources(skill_folder)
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


def declared_agents(skills_dir: Path, allowed: list[str] | None) -> dict[str, str]:
    """Sub-agent -> the skill that describes it, for the skills an agent may
    use (None or '*': all). run_sub_agent runs only these: no delegation
    without a skill that says when and how."""
    agents: dict[str, str] = {}
    for skill in list_skills_in_project(skills_dir):
        if is_allowed(skill, allowed):
            for agent in skill.skill_md.agents:
                agents.setdefault(agent, skill.name)
    return agents
