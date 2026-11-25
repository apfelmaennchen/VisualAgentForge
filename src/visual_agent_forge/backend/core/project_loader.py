"""
Visual Agent Forge - Projects
=============================
The registry of projects (`projects.json` in the VAF folder), creating a
project, and the FastAPI dependency that turns a request's X-API-Key into
its ProjectContext.

projects.json keeps, per project, its folder and the SHA-256 hash of its
API key, never the key itself (the UI keeps the keys it knows in
project_keys.json, see frontend/project_workspace.py). The API, the CLI and
the startup clean-up read it through `registered_projects()`; it is written
atomically, and a file that cannot be read is an error, never "no
projects": writing it back would drop every project in it.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header
from pydantic import BaseModel, ConfigDict, ValidationError

from visual_agent_forge.backend.core import examples
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.vaf_exceptions import InvalidAPIKeyError, ProjectConfigError
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.projects import CreateProjectRequest, CreateProjectResponse, ProjectInfo
from visual_agent_forge.config import settings

# Contexts of the keys seen so far (by key hash): a request must not read
# projects.json. Each context also caches its .env (see ProjectContext).
_KEY_CACHE: dict[str, ProjectContext] = {}


class ProjectRecord(BaseModel):
    """One entry of projects.json."""

    model_config = ConfigDict(extra="allow")  # fields of other versions survive a rewrite

    id: str
    name: str
    slug: str
    path: str = ""
    api_key_hash: str = ""
    created_at: str | None = None


# --- registry ----------------------------------------------------------------


def registered_projects() -> list[ProjectRecord]:
    """All registered projects, sorted by slug; [] if there is no
    projects.json yet. ProjectConfigError if it cannot be read."""
    try:
        data = json.loads(settings.PROJECTS_JSON.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as err:
        raise ProjectConfigError(f"Cannot read {settings.PROJECTS_JSON}: {err}") from err
    try:
        records = [ProjectRecord.model_validate(entry) for entry in (data.get("projects") or {}).values()]
    except (AttributeError, ValidationError) as err:
        raise ProjectConfigError(f"Unexpected content in {settings.PROJECTS_JSON}: {err}") from err
    return sorted(records, key=lambda r: r.slug)


def _save_registry(records: list[ProjectRecord]) -> None:
    """Writes projects.json atomically: a crash leaves the old file, not half a new one."""
    path = settings.PROJECTS_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"projects": {r.id: r.model_dump() for r in records}}
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".projects-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def build_project_context(project_id: str, name: str, slug: str, raw_path: str) -> ProjectContext:
    """The context of a project: its folders by the fixed layout (settings.*_DIRNAME)."""
    project_path = Path(raw_path).expanduser() if raw_path else settings.PROJECTS_DIR / slug
    return ProjectContext(
        id=project_id,
        name=name,
        slug=slug,
        path=project_path,
        db_path=project_path / settings.FORGE_DIRNAME / settings.DB_DIRNAME / settings.DB_NAME,
        workbench_dir=project_path / settings.FORGE_DIRNAME / settings.WORKBENCH_DIRNAME,
        knowledge_dir=project_path / settings.KNOWLEDGE_DIRNAME,
        skills_dir=project_path / settings.SKILLS_DIRNAME,
        agents_dir=project_path / settings.AGENTS_DIRNAME,
        tasks_dir=project_path / settings.TASKS_DIRNAME,
        flows_dir=project_path / settings.FLOWS_DIRNAME,
    )  # env_vars are read from <project>/.env on first use and when it changes


def context_of(record: ProjectRecord) -> ProjectContext:
    return build_project_context(record.id, record.name, record.slug, record.path)


# --- authentication ----------------------------------------------------------


def _key_hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def invalidate_key_cache() -> None:
    _KEY_CACHE.clear()


def resolve_project_from_key(x_api_key: str | None) -> ProjectContext:
    """The project of an API key. Its folders are (re)created on every
    request: a folder deleted by hand while VAF runs comes back empty
    instead of breaking the tools that write into it."""
    if not x_api_key:
        raise InvalidAPIKeyError("X-API-Key header is missing or empty.")
    key_hash = _key_hash(x_api_key)
    project = _KEY_CACHE.get(key_hash)
    if project is None:
        record = next((r for r in registered_projects() if r.api_key_hash == key_hash), None)
        if record is None:
            raise InvalidAPIKeyError("Provided X-API-Key does not match any valid project.")
        project = _KEY_CACHE[key_hash] = context_of(record)
    project.ensure_directories()
    return project


def get_current_project(x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None) -> ProjectContext:
    """FastAPI dependency: the project of the request's X-API-Key."""
    return resolve_project_from_key(x_api_key)


CurrentProject = Annotated[ProjectContext, Depends(get_current_project)]


# --- creating a project ------------------------------------------------------


def project_info(project: ProjectContext) -> ProjectInfo:
    """What API clients learn about a project: name and folders, never
    the values of its .env."""
    return ProjectInfo(**{name: str(getattr(project, name)) for name in ProjectInfo.model_fields})


def create_new_project(req: CreateProjectRequest) -> CreateProjectResponse:
    """Creates the folder with the core of the project template and the
    example packs asked for, a .env and a git repository, and registers the
    project. If a step fails, the new folder
    is removed again, so the same name can be tried again. The database is
    created on first use (with its virtual tables, see core/database.py)."""
    records = registered_projects()  # before anything is created: an unreadable registry stops here
    project_dir = settings.PROJECTS_DIR / req.slug
    if project_dir.exists():
        raise ValueError(f"Project directory '{req.slug}' already exists.")
    if any(r.slug == req.slug for r in records):
        raise ValueError(f"A project '{req.slug}' is already registered.")

    raw_api_key = f"vaf_live_{secrets.token_urlsafe(24)}"
    record = ProjectRecord(
        id=f"proj_{req.slug}_{secrets.token_hex(4)}",
        name=req.name,
        slug=req.slug,
        path=str(project_dir),
        api_key_hash=_key_hash(raw_api_key),
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    project = context_of(record)
    try:
        # The core of the template and the example packs asked for, not all of it
        project_dir.mkdir(parents=True)
        examples.install(project_dir, req.examples, with_core=True)
        project.ensure_directories()
        project.env_file.write_text(
            f"# Settings and secrets of the project '{req.name}'. Not in git (see .gitignore).\n"
            "# All names with examples: .env.example\n",
            encoding="utf-8",
        )
        _init_git(project_dir)
        _save_registry([*records, record])
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    invalidate_key_cache()
    logger.info(f"Created project '{req.slug}' in {project_dir}.")
    return CreateProjectResponse(
        project_id=record.id,
        name=req.name,
        slug=req.slug,
        path=str(project_dir),
        api_key=raw_api_key,
        message="Store this API key securely. It will not be shown again!",
    )


def _init_git(project_dir: Path) -> None:
    """A git repository for the project's files (the template's .gitignore
    keeps .env and .forge/ out). Without git the project still works."""
    try:
        subprocess.run(["git", "init"], cwd=project_dir, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as err:
        logger.warning(f"Could not initialize a git repository in {project_dir}: {err}")
