"""
Visual Agent Forge - Task Schemas
==================================
Pydantic schemas for task specification, frontmatter metadata, and project task listings.
"""

from typing import Literal, Optional, List, Dict, Any
from pydantic import BaseModel, ConfigDict, Field

# Define explicit output formats supported by your orchestrator engine
OutputFormatType = Literal[
    "text",
    "json",
    "yaml",
    "markdown",
    "csv",
    "xml"
]
# TODO extend orchestrator to work with schemas for CSV and YAML
"""
How the orchestrator uses them: JSON passes output_schema (or "json") to
Ollama's format option, in the one call of an agent without tools or in the
call after the tool loop (see FORMAT_REQUEST). YAML and CSV could ask for
JSON the same way and convert it (yaml.dump, csv.writer); not built yet.
"""

class TaskConfig(BaseModel):
    """Configuration model parsed from a TASK.md file's frontmatter and body."""

    model_config = ConfigDict(extra="ignore")

    name: str
    description: Optional[str] = None
    input_variables: List[str] = Field(
        default_factory=list,
        description="List of required variable names expected in prompt template.",
    )
    output_format: OutputFormatType = Field(
        default="text",
        description="Expected format: 'text', 'json', 'yaml', 'markdown', 'csv', 'xml'.",
    )
    output_schema: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional JSON Schema object for structured output validation (used when output_format='json').",
    )
    prompt_template: str = Field(
        ...,
        description="Task prompt body with optional template placeholders like {{ input_var }}.",
    )


class TaskInfo(BaseModel):
    """Summary representation of a Task file inside a project."""

    name: str
    task_id: str = Field(
        ...,
        description="Identifier relative to tasks_dir (e.g., 'research/fetch_news').",
    )
    file_name: str
    file_path: str
    config: TaskConfig
    builtin: bool = Field(default=False, description="Ships with VAF (the project has no file of that id)")