# backend/schemas/project.py
import os
from pathlib import Path
from typing import Dict, Optional

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class CreateProjectRequest(BaseModel):
    name: str = Field(..., examples=["My Agent Project"])
    slug: str = Field(
        ...,
        examples=["my_agent_project"],
        description="Folder name: lower-case letters, digits, '_' and '-'",
        pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$",
    )


class CreateProjectResponse(BaseModel):
    project_id: str
    name: str
    slug: str
    path: str | Path
    api_key: str
    message: str


class ProjectContext(BaseModel):
    id: str
    name: str
    slug: str
    path: str | Path
    db_path: str | Path
    workbench_dir: str | Path
    knowledge_dir: str | Path
    skills_dir: str | Path
    agents_dir: str | Path
    tasks_dir: str | Path
    flows_dir: str | Path

    # Project secrets/settings from <project>/.env (kept in memory only)
    env_vars: Dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")

    # Modification time of the .env the env_vars were read from
    _env_mtime: float | None = PrivateAttr(default=None)

    @property
    def env_file(self) -> Path:
        return Path(self.path) / ".env"

    def refresh_env(self) -> None:
        """Re-reads the project's .env if it changed since it was last read.

        The context is cached per API key for the server's lifetime; without
        this, values added to .env while the app runs (e.g. SMTP settings
        next to working IMAP settings) were only seen after a restart.
        """
        try:
            mtime = self.env_file.stat().st_mtime
        except OSError:
            return  # no .env: keep what was given (e.g. in tests)
        if mtime != self._env_mtime:
            self.env_vars = {k: v for k, v in dotenv_values(self.env_file).items() if k and v is not None}
            self._env_mtime = mtime

    def env_names(self, prefix: str) -> list[str]:
        """Names (never values) of the configured variables with a prefix,
        for error messages."""
        self.refresh_env()
        names = set(self.env_vars) | set(os.environ)
        return sorted(n for n in names if n.startswith(prefix))

    def missing_env_message(self, what: str, missing: list[str], prefix: str) -> str:
        found = self.env_names(prefix)
        return (
            f"{what} is not configured: {', '.join(missing)} missing in {self.env_file}. "
            f"Found {prefix}* settings: {', '.join(found) if found else 'none'}."
        )

    def ensure_directories(self) -> None:
        """Iterates all folders and paths in the context and creates them if non-existent."""
        for field_name, value in self:
            if isinstance(value, (str, Path)):
                path_obj = Path(value)
                if field_name.endswith("_path") or path_obj.suffix:
                    path_obj.parent.mkdir(parents=True, exist_ok=True)
                elif field_name.endswith("_dir") or field_name == "path":
                    path_obj.mkdir(parents=True, exist_ok=True)

    def get_env(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """
        Hierarchischer Lookup:
        1. Level-3 (Project .env)
        2. Level-1 / Level-2 (Process os.environ)
        3. Default Fallback
        """
        self.refresh_env()
        if key in self.env_vars:
            return self.env_vars[key]
        return os.environ.get(key, default)

    def get_merged_env(self) -> Dict[str, str]:
        """
        Erstellt ein vollständiges Environment-Dict für Subprozesse.
        Kombiniert os.environ mit den projekt-spezifischen Overrides.
        """
        self.refresh_env()
        merged = os.environ.copy()
        merged.update(self.env_vars)
        return merged


class ResolvedProjectResponse(ProjectContext):
    """Project metadata and folders for API clients; never the .env values."""

    model_config = ConfigDict(extra="ignore")
    env_vars: Dict[str, str] = Field(default_factory=dict, exclude=True)
