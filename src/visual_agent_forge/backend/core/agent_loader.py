"""
Visual Agent Forge - Agent Loader
=================================
Agent definitions: agents/<agent_id>.md, YAML frontmatter (model, tools,
skills, ...) and the system prompt as body.

The id is the file name without `.md`. Files may sit in sub-folders of
agents/ to keep what belongs together (see definition_paths); the id stays
the file name, so references do not change when a file moves.

Built-in agents ship with VAF (BUILTIN_AGENTS_DIR: Trico, vaf_builder) and
improve with every update. A project file with the same id replaces one (it
is what saving a built-in agent in the inspector writes); deleting that
file brings the built-in back. Like built-in skills.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core import definition_paths
from visual_agent_forge.backend.core.frontmatter import split_frontmatter
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import PACKAGE_DIR

BUILTIN_AGENTS_DIR = PACKAGE_DIR / "builtin_agents"


def load_from_file(file_path: Path) -> AgentConfig:
    return load_from_text(file_path.read_text(encoding="utf-8"), file_path)


def load_from_text(text: str, source: Path | str) -> AgentConfig:
    """An agent file's content, e.g. one a builder answer brings along;
    ValueError / ValidationError name `source`."""
    frontmatter, body = split_frontmatter(text, source)
    frontmatter.setdefault("name", Path(str(source)).stem)
    return AgentConfig(**frontmatter, system_prompt=body.strip())


def _ids(folder: Path) -> set[str]:
    return set(definition_paths.files_by_id(folder))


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
    one; FileNotFoundError if there is none. The id is a file name, found
    in any sub-folder: '../x' or 'sub/x' finds nothing."""
    if not agent_id:
        raise ValueError("Execution requires an 'agent_id'.")
    clean_id = agent_id.removesuffix(".md")
    for folder in (Path(project.agents_dir), BUILTIN_AGENTS_DIR):
        path = definition_paths.find(folder, clean_id)
        if path is not None:
            return clean_id, path
    raise FileNotFoundError(f"Agent spec '{agent_id}' not found in {project.agents_dir}.")
