# backend/core/project_loader.py
import hashlib
import json
import secrets
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from dotenv import dotenv_values
from fastapi import Depends, Header
from sqlalchemy import create_engine

from visual_agent_forge.backend.core.vaf_exceptions import (
    InvalidAPIKeyError,
    ProjectConfigError,
)
from visual_agent_forge.backend.models import Base
from visual_agent_forge.backend.schemas.project import (
    CreateProjectRequest,
    CreateProjectResponse,
    ProjectContext,
)
from visual_agent_forge.config import settings

# In-memory cache mapping hashed API keys to ProjectContext instances
_KEY_CACHE: dict[str, ProjectContext] = {}


def invalidate_key_cache() -> None:
    """Clears the key cache so newly created or updated projects are recognized immediately."""
    _KEY_CACHE.clear()

def load_project_env_vars(project_path: Path) -> dict[str, str]:
    """Liest die Level-3 .env-Datei eines Projekts als isoliertes Dictionary aus."""
    env_file = project_path / ".env"
    if env_file.is_file():
        # dotenv_values liest die Datei als dict, ohne os.environ zu verändern
        return {k: v for k, v in dotenv_values(env_file).items() if k and v is not None}
    return {}

def build_project_context(project_id: str, name: str, slug: str, raw_path: str) -> ProjectContext:
    """Constructs a ProjectContext object based on the provided path and configuration settings."""
    project_path = Path(raw_path).expanduser() if raw_path else Path.home() / "VisualAgentForge" / "projects" / slug
    project_env = load_project_env_vars(project_path)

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
        env_vars=project_env,
    )
# ToDo Introduce the .env concept throughout the project

"""
In ScriptStepHandler oder Subprozessen:
Beim Ausführen von Python-Scripten oder Shell-Befehlen wird das gemergte Dict direkt an subprocess übergeben. 
Der Hauptprozess bleibt sauber, aber das Skript sieht alle 3 Ebenen:

import subprocess

# In deinem ScriptStepHandler / Runner:
env_for_script = project_ctx.get_merged_env()

subprocess.run(
    ["python", "script.py"],
    cwd=project_ctx.path,
    env=env_for_script,  # Subprozess erbt process env + Level-3 overrides
    check=True
)

In Python-Tools / API-Clients:
Tools greifen über project_ctx.get_env(...) auf ihre Keys zu, anstatt hart os.getenv(...) zu rufen:

def custom_api_tool(_project: ProjectContext, query: str) -> str:
    api_key = _project.get_env("MY_SERVICE_API_KEY")
    if not api_key:
        return "Error: MY_SERVICE_API_KEY is not set in project or global environment."
        
from contextlib import contextmanager
import os

@contextmanager
def temporary_env(env_overrides: dict[str, str]):
    original_env = {}
    for key, value in env_overrides.items():
        original_env[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        yield
    finally:
        for key, original_value in original_env.items():
            if original_value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = original_value

# Verwendung nur punktuell beim Aufruf der sturen Library:
with temporary_env(project_ctx.env_vars):
    third_party_lib.do_something()

"""


def resolve_project_from_key(x_api_key: str) -> ProjectContext:
    """Resolves an incoming API key to its corresponding ProjectContext.

    Checks the in-memory cache first; on a cache miss, parses the projects JSON
    configuration file and validates the SHA-256 key hash. Automatically ensures
    all project directories exist on disk.
    """
    if not x_api_key:
        raise InvalidAPIKeyError("X-API-Key header is missing or empty.")

    if not settings.PROJECTS_JSON.exists():
        raise ProjectConfigError(f"Config file missing: {settings.PROJECTS_JSON}")

    key_hash = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()

    if key_hash in _KEY_CACHE:
        project_ctx = _KEY_CACHE[key_hash]
        project_ctx.ensure_directories()
        return project_ctx

    try:
        with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        raise ProjectConfigError(f"Failed to parse projects JSON: {e}") from e

    for project_info in data.get("projects", {}).values():
        if project_info.get("api_key_hash") == key_hash:
            project_ctx = build_project_context(
                project_id=project_info.get("id", ""),
                name=project_info.get("name", ""),
                slug=project_info.get("slug", "default"),
                raw_path=project_info.get("path", ""),
            )
            # Ensure directory integrity on every key resolution
            project_ctx.ensure_directories()
            _KEY_CACHE[key_hash] = project_ctx
            return project_ctx

    raise InvalidAPIKeyError("Provided X-API-Key does not match any valid project.")


def create_new_project(req: CreateProjectRequest) -> CreateProjectResponse:
    """Service function to handle full initialization of a new project workspace."""
    settings.VAF_DIR.mkdir(parents=True, exist_ok=True)
    project_dir = settings.PROJECTS_DIR / req.slug

    if project_dir.exists():
        raise ValueError(f"Project directory '{req.slug}' already exists.")

    # 1. Generate API key hash and project ID
    raw_api_key = f"vaf_live_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
    project_id = f"proj_{req.slug}_{secrets.token_hex(4)}"

    # 2. Build context and dynamically create required directory structure
    ctx = build_project_context(project_id=project_id, name=req.name, slug=req.slug, raw_path=str(project_dir))
    ctx.ensure_directories()

    # 3. Copy default project templates if present
    template_dir = settings.TEMPLATES_DIR
    if template_dir.exists():
        shutil.copytree(template_dir, ctx.path, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))

    # 4. Write initial .env configuration
    env_file = Path(ctx.path) / ".env"
    if not env_file.exists():
        env_file.write_text(f"# Secrets and configuration for {req.name}\nVAF_PROJECT_SLUG={req.slug}\n", encoding="utf-8")

    # 5. Initialize local Git repository
    try:
        subprocess.run(["git", "init"], cwd=ctx.path, capture_output=True, check=True)
    except Exception as e:
        print(f"Warning: Could not initialize Git repository in {ctx.path}: {e}")

    # 6. Initialize project SQLite database tables
    engine = create_engine(f"sqlite:///{ctx.db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    # 7. Register new project metadata in projects.json
    projects_data = {"projects": {}}
    if settings.PROJECTS_JSON.exists():
        try:
            with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
                projects_data = json.load(f)
        except json.JSONDecodeError:
            pass

    projects_data.setdefault("projects", {})[project_id] = {
        "id": project_id,
        "name": req.name,
        "api_key_hash": key_hash,
        "slug": req.slug,
        "path": str(ctx.path),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    with open(settings.PROJECTS_JSON, "w", encoding="utf-8") as f:
        json.dump(projects_data, f, indent=2)

    invalidate_key_cache()

    return CreateProjectResponse(
        project_id=project_id,
        name=req.name,
        slug=req.slug,
        path=str(ctx.path),
        api_key=raw_api_key,
        message="Store this API key securely. It will not be shown again!"
    )


def get_current_project(
    x_api_key: Annotated[str, Header(alias="X-API-Key")],
) -> ProjectContext:
    """FastAPI Dependency: Authenticates requests using the X-API-Key header."""
    return resolve_project_from_key(x_api_key)


# Type alias for dependency injection across endpoint routes
CurrentProject = Annotated[ProjectContext, Depends(get_current_project)]