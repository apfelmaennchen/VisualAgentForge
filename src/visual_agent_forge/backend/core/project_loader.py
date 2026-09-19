# backend/core/project_loader.py
import hashlib
import json
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header

from visual_agent_forge.backend.core.vaf_exceptions import (
    InvalidAPIKeyError,
    ProjectConfigError,
)
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import settings

# In-memory cache for hashed API keys mapping to ProjectContext instances
_KEY_CACHE: dict[str, ProjectContext] = {}


def invalidate_key_cache() -> None:
    """Clears the key cache so newly created or updated projects are recognized immediately."""
    _KEY_CACHE.clear()


def resolve_project_from_key(x_api_key: str) -> ProjectContext:
    """Resolves an incoming API key to its corresponding ProjectContext.

    Checks the in-memory cache first; on a cache miss, parses the projects JSON
    configuration file and validates the SHA-256 key hash.
    """
    if not x_api_key:
        raise InvalidAPIKeyError("X-API-Key header is missing or empty.")

    if not settings.PROJECTS_JSON.exists():
        raise ProjectConfigError(f"Config file missing: {settings.PROJECTS_JSON}")

    key_hash = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()

    if key_hash in _KEY_CACHE:
        return _KEY_CACHE[key_hash]

    try:
        with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        raise ProjectConfigError(f"Failed to parse projects JSON: {e}") from e

    # Iterate over dictionary values directly (PERF102: project_id key is unused in loop)
    for project_info in data.get("projects", {}).values():
        if project_info.get("api_key_hash") == key_hash:
            raw_path = project_info.get("path")
            if raw_path:
                project_path = Path(raw_path).expanduser()
            else:
                slug = project_info.get("slug", "default")
                project_path = Path.home() / "VisualAgentForge" / "projects" / slug

            project_ctx = ProjectContext(
                db_path=project_path / settings.FORGE_DIRNAME / settings.DB_DIRNAME / settings.DB_NAME,
                workbench_dir=project_path / settings.FORGE_DIRNAME / settings.WORKBENCH_DIRNAME,
                knowledge_dir=project_path / settings.KNOWLEDGE_DIRNAME,
                skills_dir=project_path / settings.SKILLS_DIRNAME,
                agents_dir=project_path / settings.AGENTS_DIRNAME,
                tasks_dir=project_path / settings.TASKS_DIRNAME,
                flows_dir=project_path / settings.FLOWS_DIRNAME,
                **project_info,
            )

            _KEY_CACHE[key_hash] = project_ctx
            return project_ctx

    raise InvalidAPIKeyError("Provided X-API-Key does not match any valid project.")


def get_current_project(
    x_api_key: Annotated[str, Header(alias="X-API-Key")],
) -> ProjectContext:
    """FastAPI Dependency: Authenticates requests using the X-API-Key header.

    Catches missing keys or invalid hashes and raises domain-specific exceptions.
    """
    return resolve_project_from_key(x_api_key)


# Type alias for easy dependency injection in endpoint definitions
CurrentProject = Annotated[ProjectContext, Depends(get_current_project)]