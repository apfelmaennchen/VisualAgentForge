"""
Visual Agent Forge - Task Loader
================================
Task definitions: tasks/<task_id>.md, YAML frontmatter (input_variables,
output_format, output_schema, ...) and the prompt template (Jinja) as body.

The id is the file name without `.md` (`<id>.task.md` is accepted too).
Only files directly in tasks/ are tasks: the list offers exactly what a
flow step or the Tasks view can run.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.task_files import TaskConfig, TaskInfo

# Older task files named the agent; the agent is chosen by the step or the view now
_DEPRECATED_KEYS = ("agent_id", "agent")


def load_from_file(file_path: Path) -> TaskConfig:
    frontmatter, body = read_frontmatter(file_path)
    frontmatter.setdefault("name", file_path.stem)
    for key in _DEPRECATED_KEYS:
        frontmatter.pop(key, None)
    return TaskConfig(**frontmatter, prompt_template=body.strip())


def list_tasks(tasks_dir: Path) -> list[TaskInfo]:
    """All tasks that load; broken files are logged and left out."""
    tasks_dir = Path(tasks_dir)
    if not tasks_dir.is_dir():
        return []
    tasks: list[TaskInfo] = []
    for file_path in sorted(tasks_dir.glob("*.md")):
        try:
            config = load_from_file(file_path)
        except Exception as err:
            logger.warning(f"Skipping task {file_path.name}: {err}")
            continue
        tasks.append(TaskInfo(
            name=config.name,
            task_id=file_path.stem,
            file_name=file_path.name,
            file_path=str(file_path),
            config=config,
        ))
    return tasks


def task_file(tasks_dir: Path, task_id: str) -> Path:
    """The file of a task; FileNotFoundError if there is none. The id is a
    file name: '../x' or 'sub/x' does not leave tasks/."""
    clean_id = task_id.removesuffix(".md").removesuffix(".task")
    tasks_dir = Path(tasks_dir)
    for path in (tasks_dir / f"{clean_id}.md", tasks_dir / f"{clean_id}.task.md"):
        if path.resolve().parent == tasks_dir.resolve() and path.is_file():
            return path
    raise FileNotFoundError(f"Task specification '{task_id}' not found in project scope.")
