"""
Visual Agent Forge - Agent Loader
=================================
Agent definitions: agents/<agent_id>.md, YAML frontmatter (model, tools,
skills, ...) and the system prompt as body.

The id is the file name without `.md`. Only files directly in agents/ are
agents: the list offers exactly what a job can run.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.backend.schemas.project import ProjectContext

def load_from_file(file_path: Path) -> AgentConfig:
    frontmatter, body = read_frontmatter(file_path)
    frontmatter.setdefault("name", file_path.stem)
    return AgentConfig(**frontmatter, system_prompt=body.strip())


def agent_ids(agents_dir: Path) -> list[str]:
    """The ids of all agents (sorted), without reading the files."""
    return sorted(path.stem for path in Path(agents_dir).glob("*.md")) if Path(agents_dir).is_dir() else []


def agent_file(project: ProjectContext, agent_id: str) -> tuple[str, Path]:
    """(clean id, file) of an agent; FileNotFoundError if there is none.
    The id is a file name: '../x' or 'sub/x' does not leave agents/."""
    if not agent_id:
        raise ValueError("Execution requires an 'agent_id'.")
    clean_id = agent_id.removesuffix(".md")
    agents_dir = Path(project.agents_dir)
    path = agents_dir / f"{clean_id}.md"
    if path.resolve().parent != agents_dir.resolve() or not path.is_file():
        raise FileNotFoundError(f"Agent spec '{agent_id}' not found at {path}.")
    return clean_id, path
