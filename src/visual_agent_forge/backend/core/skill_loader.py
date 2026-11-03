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
  resolved, so '..' and symlinks cannot leave it), as text. A Markdown
  file too long for one read comes as its outline, then by section: a
  32k context of a local model holds an agent's prompt and one section of
  the docs, not the whole page on flows. A skill may keep its files in a sub-folder (`resources_dir`).
- Built-in skills ship with VAF (BUILTIN_SKILLS_DIR) and are offered in
  every project next to its own skills; a project skill with the same name
  wins. They always match the installed version, e.g. `vaf_help`, whose
  files are the docs/ pages: packaged into the wheel, read from the
  repository's docs/ when running from a source checkout.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.skill_files import SkillInfo, SkillMD
from visual_agent_forge.config import PACKAGE_DIR

# About 4,000 tokens: one read leaves room in a 32k context for the agent's
# prompt, its tools and the conversation
MAX_READ_CHARS = 16_000
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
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
    skill_name: str, resource_path: str, skills_dir: Path, allowed: list[str] | None = None,
    section: str | None = None,
) -> str:
    """One text file from a skill folder; a long Markdown file as its
    outline, or one section of it."""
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
    label = f"{skill.name} -> {resource_path}"
    lines = content.splitlines()
    headings = _headings(lines)

    if section and str(section).strip():
        if not headings:
            raise ValueError(f"'{resource_path}' has no headings; load it without a section.")
        start, end = _section(headings, len(lines), str(section), resource_path)
        content, label = "\n".join(lines[start:end]), f"{label} § {headings[_index(headings, start)][2]}"
        inner = [h for h in headings if start < h[0] < end]
        if len(content) > MAX_READ_CHARS and inner:
            return _outline(label, content, inner, start, end, lines, resource_path, skill.name)
        return f"Loaded Skill Resource [{label}]:\n\n{content}"

    if len(content) <= MAX_READ_CHARS:
        return f"Loaded Skill Resource [{label}]:\n\n{content}"
    if not headings:
        raise ValueError(
            f"'{resource_path}' has {len(content):,} characters, more than one read "
            f"({MAX_READ_CHARS:,}), and no headings to load it by section."
        )
    return _outline(label, content, headings, 0, len(lines), lines, resource_path, skill.name)


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """(line, level, title) of the Markdown headings; '#' lines in code
    blocks (Python comments, shell prompts) are none."""
    found, fence = [], ""
    for number, line in enumerate(lines):
        if marker := _FENCE.match(line):
            mark = marker.group(1)
            if not fence:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence) and not line.strip()[len(mark):]:
                fence = ""  # a fence closes only with its own kind, at least as long, nothing after it
        elif not fence and (match := _HEADING.match(line)):
            found.append((number, len(match.group(1)), match.group(2).strip()))
    return found


def _end(headings: list[tuple[int, int, str]], position: int, total: int) -> int:
    """Where the section of headings[position] ends: at the next heading of
    its level or above."""
    level = headings[position][1]
    return next((h[0] for h in headings[position + 1:] if h[1] <= level), total)


def _index(headings: list[tuple[int, int, str]], line: int) -> int:
    return next(i for i, h in enumerate(headings) if h[0] == line)


def _plain(title: str) -> str:
    return normalize_str(re.sub(r"[`*_]", "", title)).strip()


def _section(headings, total: int, wanted: str, resource_path: str) -> tuple[int, int]:
    """The lines of the section named `wanted`: its exact title, else the
    one title that contains it."""
    key = _plain(wanted.lstrip("#").strip())
    exact = [i for i, h in enumerate(headings) if _plain(h[2]) == key]
    matches = exact or [i for i, h in enumerate(headings) if key and key in _plain(h[2])]
    if len(matches) != 1:
        titles = [headings[i][2] for i in matches] if matches else [h[2] for h in headings if h[1] <= 3]
        problem = "matches several sections" if matches else "is no section"
        raise ValueError(f"'{wanted}' {problem} of '{resource_path}'. Sections: " + "; ".join(titles))
    position = matches[0]
    return headings[position][0], _end(headings, position, total)


def _outline(label: str, content: str, headings, begin: int, total: int, lines: list[str],
             resource_path: str, skill_name: str) -> str:
    """The headings of a text too long for one read, each with its size, so
    the agent loads the one section that answers. The text before the first
    sub-heading (what the page is about) comes along: no section holds it."""
    top = min(h[1] for h in headings)
    rows = []
    for position, (line, level, title) in enumerate(headings):
        if level > top + 2:
            continue  # deeper headings are inside their parent's size
        size = len("\n".join(lines[line:_end(headings, position, total)])) // 4
        rows.append(f"{'  ' * (level - top)}- {title} (~{size:,} tokens)")
    lead_end = next((h[0] for h in headings if h[0] > begin), total)
    lead = "\n".join(lines[begin:lead_end]).strip()
    lead = f"\n\nIts beginning:\n\n{lead}" if lead and len(lead) <= MAX_READ_CHARS // 3 else ""
    return (
        f"Outline of [{label}]: about {len(content) // 4:,} tokens, too long for one read. Load the "
        f"section that answers: load_skill_resource(skill_name='{skill_name}', "
        f"resource_path='{resource_path}', section=...), with one of the headings below as it is "
        f"written.\n\n" + "\n".join(rows) + lead
    )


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
