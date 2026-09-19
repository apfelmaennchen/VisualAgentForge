import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, BackgroundTasks, status, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Any, Dict
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db, get_session_by_path
from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.schemas.knowledge import IngestDirectoryRequest, IngestTaskResponse
from visual_agent_forge.backend.services.knowledge.knowledge_service import KnowledgeService

router = APIRouter()


def run_ingestion_task(
        task_id: str,
        db_path: Path,
        target_dir: Path,
        sub_path: Optional[str] = None
):
    """Background Worker: Erstellt eine eigene Session außerhalb des Request-Lifecycles."""
    session = get_session_by_path(db_path)
    try:
        service = KnowledgeService(db_session=session)
        # HIER: sub_path übergeben, damit file_path in DB mit Unterordner gespeichert wird!
        service.ingest_directory(target_dir=target_dir, sub_path=sub_path)
    except Exception as e:
        print(f"[{task_id}] Fehler bei Ingestion Task: {e}")
    finally:
        session.close()


@router.post(
    "/ingest",
    response_model=IngestTaskResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Startet die Dokumenten-Indizierung im Hintergrund",
)
def ingest_knowledge_background(
    payload: IngestDirectoryRequest,
    background_tasks: BackgroundTasks,
    project: CurrentProject,
):
    project_dir = Path(project.path)
    db_path = Path(project.db_path)

    base_knowledge_dir = project.knowledge_dir
    base_dir = Path(base_knowledge_dir) if base_knowledge_dir else project_dir / "knowledge"

    sub_path_str: Optional[str] = None

    if payload.sub_dir and payload.sub_dir.strip():
        # Verhindert Pfad-Traversal
        clean_sub_dir = Path(payload.sub_dir).relative_to("/") if Path(payload.sub_dir).is_absolute() else Path(payload.sub_dir)
        target_dir = base_dir / clean_sub_dir
        sub_path_str = clean_sub_dir.as_posix()
    else:
        target_dir = base_dir

    if not target_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Das angeforderte Verzeichnis existiert nicht: {target_dir}"
        )

    task_id = str(uuid.uuid4())

    background_tasks.add_task(
        run_ingestion_task,
        task_id=task_id,
        db_path=db_path,
        target_dir=target_dir,
        sub_path=sub_path_str,  # Target sub-path pass through
    )

    return IngestTaskResponse(
        task_id=task_id,
        message=f"Ingestion gestartet für Pfad: '{target_dir.relative_to(project_dir)}' (inkl. Unterordner)",
        status="processing"
    )


class SearchRequest(BaseModel):
    query: str
    sub_path: Optional[str] = None
    limit: int = 5


@router.post("/search", response_model=List[Dict[str, Any]])
def search_knowledge(
        req: SearchRequest,
        db: Session = Depends(get_db)
):
    service = KnowledgeService(db_session=db)
    results = service.search_hybrid(
        query=req.query,
        sub_path=req.sub_path,
        limit=req.limit
    )
    return results