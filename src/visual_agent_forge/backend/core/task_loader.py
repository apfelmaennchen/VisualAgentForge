"""
Visual Agent Forge - Task Loader
=================================
Utility for loading and parsing 'TASK'.md files with YAML frontmatter.
Supports recursive directory scanning within a project's tasks directory.
The file name serves as task_id to avoid having to read through every 'TASK'.md file's YAML frontmatter.
"""

from pathlib import Path
from typing import List
import yaml

from visual_agent_forge.backend.schemas.task import TaskConfig, TaskInfo


class TaskLoader:
    """Parses and manages TASK.md specification files."""

    @staticmethod
    def load_from_file(file_path: Path) -> TaskConfig:
        """Reads a single TASK.md file and parses YAML Frontmatter + Prompt Template Body."""
        raw_text = file_path.read_text(encoding="utf-8")
        if not raw_text.startswith("---"):
            raise ValueError(
                f"Invalid TASK.md format in {file_path}: Missing frontmatter delimiter ('---')"
            )

        parts = raw_text.split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"Invalid TASK.md structure in {file_path}")

        frontmatter = yaml.safe_load(parts[1]) or {}
        prompt_template = parts[2].strip()

        # Fallback for task name to filename
        if "name" not in frontmatter:
            frontmatter["name"] = file_path.stem

        # Tolerante Bereinigung alter Agent-Keys aus Altbeständen
        frontmatter.pop("agent_id", None)
        frontmatter.pop("agent", None)

        return TaskConfig(
            **frontmatter,
            prompt_template=prompt_template,
        )

    @classmethod
    def list_tasks_in_project(cls, project_dir: Path) -> List[TaskInfo]:
        """Scans the 'tasks/' folder of a project recursively for .md files."""
        tasks_dir = project_dir / "tasks"
        if not tasks_dir.exists():
            return []

        tasks = []
        for file_path in sorted(tasks_dir.rglob("*.md")):
            try:
                config = cls.load_from_file(file_path)

                rel_path = file_path.relative_to(tasks_dir)
                task_id = str(rel_path.with_suffix("")).replace("\\", "/")

                tasks.append(
                    TaskInfo(
                        name=config.name,
                        task_id=task_id,
                        file_name=file_path.name,
                        file_path=str(file_path),
                        config=config,
                    )
                )
            except Exception as e:
                print(f"Warning: Could not parse task {file_path.name}: {e}")

        return tasks

    @classmethod
    def get_task_ids_in_project(cls, project_dir: Path) -> List[str]:
        """Returns relative IDs (without .md) for all tasks, including subdirectories."""
        tasks_dir = project_dir / "tasks"
        if not tasks_dir.exists():
            return []

        task_ids = []
        for file_path in sorted(tasks_dir.rglob("*.md")):
            rel_path = file_path.relative_to(tasks_dir)
            task_id = str(rel_path.with_suffix("")).replace("\\", "/")
            task_ids.append(task_id)

        return sorted(task_ids)