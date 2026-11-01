"""
Visual Agent Forge - Task Loader
================================
Task definitions: tasks/<task_id>.md, YAML frontmatter (input_variables,
output_format, output_schema, ...) and the prompt template (Jinja) as body.

The id is the file name without `.md` (`<id>.task.md` is accepted too).
Files may sit in sub-folders of tasks/ (see definition_paths); the id
stays the file name.

Built-in tasks ship with VAF (BUILTIN_TASKS_DIR: those of Build a flow), as
built-in agents do: every project has them and they improve with updates;
a project file of the same id is a project copy that replaces one.
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core import definition_paths
from visual_agent_forge.backend.core.frontmatter import split_frontmatter
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.task_files import TaskConfig, TaskInfo
from visual_agent_forge.config import PACKAGE_DIR

BUILTIN_TASKS_DIR = PACKAGE_DIR / "builtin_tasks"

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


def builtin_task_ids() -> list[str]:
    return sorted(definition_paths.files_by_id(BUILTIN_TASKS_DIR, (".task",)))


def is_builtin(task_id: str) -> bool:
    return definition_paths.find(BUILTIN_TASKS_DIR, task_id, (".task",)) is not None


def list_tasks(tasks_dir: Path) -> list[TaskInfo]:
    """All tasks that load, the project's and the built-in ones it has no
    copy of; broken files are logged and left out."""
    tasks_dir = Path(tasks_dir)
    own = definition_paths.files_by_id(tasks_dir, (".task",)) if tasks_dir.is_dir() else {}
    builtin = {k: v for k, v in definition_paths.files_by_id(BUILTIN_TASKS_DIR, (".task",)).items() if k not in own}
    tasks: list[TaskInfo] = []
    for task_id, file_path in sorted({**own, **builtin}.items()):
        try:
            config = load_from_file(file_path)
        except Exception as err:
            logger.warning(f"Skipping task {file_path.name}: {err}")
            continue
        tasks.append(TaskInfo(
            name=config.name,
            task_id=task_id,
            # The path below tasks/, as the file API takes it (a built-in one's copy goes there too)
            file_name=file_path.name if task_id in builtin else definition_paths.relative_name(tasks_dir, file_path),
            file_path=str(file_path),
            config=config,
            builtin=task_id in builtin,
        ))
    return tasks


def task_file(tasks_dir: Path, task_id: str) -> Path:
    """The file of a task; FileNotFoundError if there is none. The id is a
    file name, found in any sub-folder: '../x' or 'sub/x' finds nothing."""
    for folder in (Path(tasks_dir), BUILTIN_TASKS_DIR):
        path = definition_paths.find(folder, task_id, (".task",))
        if path is not None:
            return path
    raise FileNotFoundError(f"Task specification '{task_id}' not found in project scope.")
