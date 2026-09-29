"""
Visual Agent Forge - Agent Loader
=================================
Agent definitions: agents/<agent_id>.md, YAML frontmatter (model, tools,
skills, ...) and the system prompt as body.

The id is the file name without `.md`. Only files directly in agents/ are
agents: the list offers exactly what a job can run.

Built-in agents ship with VAF (BUILTIN_AGENTS_DIR: Rufus, vaf_builder) and
improve with every update. A project file with the same id replaces one (it
is what saving a built-in agent in the inspector writes); deleting that
file brings the built-in back. Like built-in skills.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import PACKAGE_DIR, settings

BUILTIN_AGENTS_DIR = PACKAGE_DIR / "builtin_agents"
SUMMARY_CHARS = 160
MAX_DELEGATES = 25


def load_from_file(file_path: Path) -> AgentConfig:
    frontmatter, body = read_frontmatter(file_path)
    frontmatter.setdefault("name", file_path.stem)
    return AgentConfig(**frontmatter, system_prompt=body.strip())


def _ids(folder: Path) -> set[str]:
    return {path.stem for path in folder.glob("*.md")} if folder.is_dir() else set()


def builtin_agent_ids() -> list[str]:
    return sorted(_ids(BUILTIN_AGENTS_DIR))


def agent_ids(agents_dir: Path) -> list[str]:
    """The ids of all agents a project can run (its own and the built-in
    ones), sorted, without reading the files."""
    return sorted(_ids(Path(agents_dir)) | _ids(BUILTIN_AGENTS_DIR))


def is_builtin(agent_id: str) -> bool:
    return (BUILTIN_AGENTS_DIR / f"{agent_id}.md").is_file()


def agent_file(project: ProjectContext, agent_id: str) -> tuple[str, Path]:
    """(clean id, file) of an agent: the project's file, else the built-in
    one; FileNotFoundError if there is none. The id is a file name: '../x'
    or 'sub/x' does not leave agents/."""
    if not agent_id:
        raise ValueError("Execution requires an 'agent_id'.")
    clean_id = agent_id.removesuffix(".md")
    for folder in (Path(project.agents_dir), BUILTIN_AGENTS_DIR):
        path = folder / f"{clean_id}.md"
        if path.resolve().parent == folder.resolve() and path.is_file():
            return clean_id, path
    raise FileNotFoundError(f"Agent spec '{agent_id}' not found in {project.agents_dir}.")


def summary(path: Path) -> str:
    """An agent in one line: the first line of its prompt (they start with
    who the agent is), shortened."""
    try:
        _, body = read_frontmatter(path)
    except Exception:
        return ""
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    return first if len(first) <= SUMMARY_CHARS else first[: SUMMARY_CHARS - 1].rstrip() + "…"


def delegates(project_dir: Path, exclude: str | None = None) -> list[str]:
    """For an agent that can run_sub_agent: the agents of its project as
    '- `id`: what it does', so it delegates to agents that exist (not to
    names it remembers or invents)."""
    agents_dir = Path(project_dir) / settings.AGENTS_DIRNAME
    lines = []
    for agent_id in agent_ids(agents_dir):
        if agent_id in (exclude, "vaf_builder"):
            continue
        path = agents_dir / f"{agent_id}.md"
        if not path.is_file():
            path = BUILTIN_AGENTS_DIR / f"{agent_id}.md"
        lines.append(f"- `{agent_id}`: {summary(path)}".rstrip(": "))
        if len(lines) >= MAX_DELEGATES:
            break
    return lines
