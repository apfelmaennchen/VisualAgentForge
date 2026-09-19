# backend/api/v1/endpoints/projects.py
import hashlib
import json
import secrets
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import create_engine

from visual_agent_forge.backend.core.database import Base
from visual_agent_forge.backend.core.project_loader import (
    CurrentProject,
    invalidate_key_cache,
)
from visual_agent_forge.backend.schemas.project import (
    CreateProjectRequest,
    CreateProjectResponse,
    ProjectContext,
    ProjectInfoResponse,
    ResolvedProjectResponse,
)
from visual_agent_forge.config import settings

router = APIRouter()

# --------------------------------------------------------------------------
# Default File Templates
# --------------------------------------------------------------------------
DEFAULT_GITIGNORE = """# Visual Agent Forge Internal Storage
.forge/

# Environment Variables & Secrets
.env

# Python Bytecode & Environments
__pycache__/
*.pyc
.venv/
"""

DEFAULT_AGENT_MD = """---
name: "default_agent"
model: "gemma4:12b"
max_tool_turns: 5
tools: []
options:
  num_gpu: 48
  num_ctx: 64000
---
Du bist ein hilfreicher KI-Assistent in der Visual Agent Forge.

---user---
{{input_query}}
"""


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------
@router.get("/resolve", response_model=ResolvedProjectResponse)
def resolve_current_project(
    project: CurrentProject,
):
    """
    Löst den übergebenen X-API-Key auf und liefert die Metadaten
    sowie Pfade des zugehörigen Projekts zurück.
    """
    return project


@router.post("/", response_model=CreateProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(req: CreateProjectRequest):
    """
    Erstellt ein neues Projekt-Verzeichnis mit Unterordnern (.forge, agents, knowledge, skills, tools),
    initialisiert Git, generiert eine SQLite DB und erstellt die .env & .gitignore Dateien.
    """
    settings.VAF_DIR.mkdir(parents=True, exist_ok=True)
    project_dir = settings.PROJECTS_DIR / req.slug

    if project_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project directory '{req.slug}' already exists."
        )

    # 1. API-Key & Project ID erzeugen
    raw_api_key = f"vaf_live_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
    project_id = f"proj_{req.slug}_{secrets.token_hex(4)}"

    # 2. Ordnerstruktur via globale Settings auflösen und automatisch anlegen
    paths = settings.get_project_paths(project_dir).ensure_exists()
    db_path = paths.db_dir / "forge.db"

    # 3. Projektdateien (.env, .gitignore, agents/default.md) anlegen
    (paths.project_dir / ".gitignore").write_text(DEFAULT_GITIGNORE, encoding="utf-8")
    (paths.project_dir / ".env").write_text(f"# Secrets and configuration for {req.name}\nVAF_PROJECT_SLUG={req.slug}\n", encoding="utf-8")
    (paths.agents_dir / "default.md").write_text(DEFAULT_AGENT_MD, encoding="utf-8")

    # 4. Git Repository initialisieren
    try:
        subprocess.run(["git", "init"], cwd=paths.project_dir, capture_output=True, check=True)
    except Exception as e:
        print(f"Warning: Could not initialize git repository in {paths.project_dir}: {e}")

    # 5. Tabellen in der projekteigenen SQLite-DB anlegen
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    # 6. In projects.json eintragen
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
        "path": str(paths.project_dir),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    with open(settings.PROJECTS_JSON, "w", encoding="utf-8") as f:
        json.dump(projects_data, f, indent=2)

    # 7. In-Memory Key-Cache invalidieren
    invalidate_key_cache()

    return CreateProjectResponse(
        project_id=project_id,
        name=req.name,
        slug=req.slug,
        path=str(paths.project_dir),
        api_key=raw_api_key,
        message="Speichere diesen API Key sicher ab. Er wird nicht erneut angezeigt!"
    )


@router.get("/", response_model=List[ProjectInfoResponse])
def list_projects():
    """Listet alle registrierten Projekte auf (ohne API-Keys)."""
    if not settings.PROJECTS_JSON.exists():
        return []

    with open(settings.PROJECTS_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    projects_list = []
    for proj_id, info in data.get("projects", {}).items():
        projects_list.append(ProjectInfoResponse(
            id=info["id"],
            name=info["name"],
            slug=info["slug"],
            path=info["path"],
            created_at=info.get("created_at", "")
        ))

    return projects_list