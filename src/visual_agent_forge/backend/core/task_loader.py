"""
Visual Agent Forge - Task Loader
================================
Task definitions: tasks/<task_id>.md, YAML frontmatter (input_variables,
output_format, output_schema, ...) and the prompt template (Jinja) as body.

The id is the file name without `.md` (`<id>.task.md` is accepted too).
Files may sit in sub-folders of tasks/ (see definition_paths); the id
stays the file name.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core import definition_paths
from visual_agent_forge.backend.core.frontmatter import split_frontmatter
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.task_files import TaskConfig, TaskInfo

# Older task files named the agent; the agent is chosen by the step or the view now
_DEPRECATED_KEYS = ("agent_id", "agent")


def load_from_file(file_path: Path) -> TaskConfig:
    return load_from_text(file_path.read_text(encoding="utf-8"), file_path)


def load_from_text(text: str, source: Path | str) -> TaskConfig:
    """A task file's content, e.g. one a builder answer brings along;
    ValueError / ValidationError name `source`."""
    frontmatter, body = split_frontmatter(text, source)
    frontmatter.setdefault("name", Path(str(source)).stem)
    for key in _DEPRECATED_KEYS:
        frontmatter.pop(key, None)
    return TaskConfig(**frontmatter, prompt_template=body.strip())


def list_tasks(tasks_dir: Path) -> list[TaskInfo]:
    """All tasks that load; broken files are logged and left out."""
    tasks_dir = Path(tasks_dir)
    if not tasks_dir.is_dir():
        return []
    tasks: list[TaskInfo] = []
    for task_id, file_path in sorted(definition_paths.files_by_id(tasks_dir, (".task",)).items()):
        try:
            config = load_from_file(file_path)
        except Exception as err:
            logger.warning(f"Skipping task {file_path.name}: {err}")
            continue
        tasks.append(TaskInfo(
            name=config.name,
            task_id=task_id,
            # The path below tasks/, as the file API takes it
            file_name=definition_paths.relative_name(tasks_dir, file_path),
            file_path=str(file_path),
            config=config,
        ))
    return tasks


def task_file(tasks_dir: Path, task_id: str) -> Path:
    """The file of a task; FileNotFoundError if there is none. The id is a
    file name, found in any sub-folder: '../x' or 'sub/x' finds nothing."""
    path = definition_paths.find(Path(tasks_dir), task_id, (".task",))
    if path is not None:
        return path
    raise FileNotFoundError(f"Task specification '{task_id}' not found in project scope.")
