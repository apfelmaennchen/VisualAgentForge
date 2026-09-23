"""
Visual Agent Forge - Knowledge Index Status
===========================================
What the Knowledge view shows: the folders of knowledge/, every file with its
index status (indexed, changed since, not indexed, failed, unsupported, or
still in the index although the file is gone), the chunks of a file, and the
indexing run of each project with its progress.

Synchronous functions; call them from a worker thread.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_service import (
    KnowledgeService,
    normalize_sub_path,
)
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import (
    SUPPORTED_SUFFIXES,
    ChunkView,
    FileChunks,
    IngestionState,
    KnowledgeCounts,
    KnowledgeFileInfo,
    KnowledgeStatus,
)

IGNORED_FOLDERS = {"__pycache__", "node_modules", ".git", ".venv"}


class KnowledgePathError(ValueError):
    """A folder or file outside the knowledge folder, or one that does not exist."""


def _hidden(parts: tuple[str, ...]) -> bool:
    return any(part.startswith(".") or part in IGNORED_FOLDERS for part in parts)


def resolve_folder(project: ProjectContext, folder: str | None) -> tuple[Path, str]:
    """(absolute folder, relative folder without slashes); '' is the whole
    knowledge folder. Refuses paths that leave it."""
    base = Path(project.knowledge_dir).resolve()
    relative = normalize_sub_path(folder).rstrip("/") if folder else ""
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise KnowledgePathError(f"'{folder}' is outside the knowledge folder.")
    if relative and not target.is_dir():
        raise KnowledgePathError(f"The folder '{relative}' does not exist in knowledge/.")
    return target, target.relative_to(base).as_posix() if target != base else ""


def list_folders(project: ProjectContext) -> list[str]:
    base = Path(project.knowledge_dir)
    if not base.is_dir():
        return []
    return sorted(
        p.relative_to(base).as_posix()
        for p in base.rglob("*")
        if p.is_dir() and not _hidden(p.relative_to(base).parts)
    )


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def file_statuses(project: ProjectContext, folder: str = "") -> tuple[list[KnowledgeFileInfo], KnowledgeCounts]:
    base = Path(project.knowledge_dir)
    target, relative = resolve_folder(project, folder)
    prefix = f"{relative}/" if relative else ""

    db = get_session_by_path(project.db_path)
    try:
        records = {r.file_path: r for r in db.query(KnowledgeFile).all()}
        chunk_counts = dict(
            db.query(ChunkModel.file_path, func.count(ChunkModel.id)).group_by(ChunkModel.file_path).all()
        )
    finally:
        db.close()

    infos: dict[str, KnowledgeFileInfo] = {}
    if target.is_dir():
        for path in target.rglob("*"):
            if not path.is_file() or _hidden(path.relative_to(base).parts):
                continue
            rel = path.relative_to(base).as_posix()
            stat = path.stat()
            modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc)
            record = records.get(rel)
            chunks = chunk_counts.get(rel, 0)
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                status = "unsupported"
            elif record is not None and record.error:
                status = "failed"
            elif record is not None:
                changed = record.size != stat.st_size or record.mtime != stat.st_mtime
                status = "changed" if changed else "indexed"
            else:
                # Indexed before VAF kept track: chunks, but no record
                status = "indexed" if chunks else "not_indexed"
            infos[rel] = KnowledgeFileInfo(
                path=rel,
                status=status,
                size=stat.st_size,
                modified_at=modified,
                indexed_at=_utc(record.indexed_at) if record else None,
                chunks=chunks,
                error=record.error if record else None,
            )
    for rel in set(records) | set(chunk_counts):
        if rel in infos or (prefix and not rel.startswith(prefix)):
            continue
        record = records.get(rel)
        infos[rel] = KnowledgeFileInfo(
            path=rel,
            status="missing",
            indexed_at=_utc(record.indexed_at) if record else None,
            chunks=chunk_counts.get(rel, 0),
            error=record.error if record else None,
        )

    files = sorted(infos.values(), key=lambda f: f.path)
    counts = KnowledgeCounts(files=len(files), chunks=sum(f.chunks for f in files))
    for info in files:
        setattr(counts, info.status, getattr(counts, info.status) + 1)
    return files, counts


def knowledge_status(project: ProjectContext, folder: str = "") -> KnowledgeStatus:
    files, counts = file_statuses(project, folder)
    return KnowledgeStatus(
        folder=resolve_folder(project, folder)[1],
        folders=list_folders(project),
        files=files,
        counts=counts,
        ingestion=ingestion_tracker.get(project.id),
        embeddings_model=settings.DEFAULT_EMBEDDINGS_MODEL,
    )


def file_chunks(project: ProjectContext, path: str) -> FileChunks:
    relative = normalize_sub_path(path).rstrip("/")
    if not relative or ".." in Path(relative).parts:
        raise KnowledgePathError(f"'{path}' is not a file in the knowledge folder.")
    db = get_session_by_path(project.db_path)
    try:
        chunks = KnowledgeService(db_session=db).get_chunks_for_file(relative)
        return FileChunks(
            path=relative,
            chunks=[
                ChunkView(id=c.id, chunk_index=c.chunk_index, header_path=c.header_path, content=c.content)
                for c in chunks
            ],
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Indexing runs
# ---------------------------------------------------------------------------


class IngestionBusy(RuntimeError):
    """The project is being indexed already."""


class IngestionTracker:
    """One indexing run per project at a time, in a worker thread; its state
    (with progress) stays readable after it ended."""

    def __init__(self) -> None:
        self._states: dict[str, IngestionState] = {}
        self._lock = threading.Lock()

    def get(self, project_id: str) -> IngestionState | None:
        with self._lock:
            state = self._states.get(project_id)
            return state.model_copy(deep=True) if state else None

    def start(self, project: ProjectContext, folder: str, force: bool) -> IngestionState:
        target, relative = resolve_folder(project, folder)
        if not target.is_dir():
            raise KnowledgePathError("The project has no knowledge folder yet.")
        with self._lock:
            current = self._states.get(project.id)
            if current is not None and current.running:
                raise IngestionBusy(f"Indexing of knowledge/{current.folder} is still running.")
            state = IngestionState(folder=relative, force=force, running=True,
                                   started_at=datetime.now(timezone.utc))
            self._states[project.id] = state
        asyncio.get_running_loop().run_in_executor(None, self._run, project, state)
        return state.model_copy()

    def _run(self, project: ProjectContext, state: IngestionState) -> None:
        def progress(done: int, total: int, current: str | None) -> None:
            with self._lock:
                state.done, state.total, state.current = done, total, current

        db = get_session_by_path(project.db_path)
        try:
            result = KnowledgeService(db_session=db).ingest_directory(
                Path(project.knowledge_dir), state.folder or None, force=state.force, progress=progress
            )
            with self._lock:
                state.indexed, state.skipped, state.removed = result.indexed, result.skipped, result.removed
                state.errors = result.errors
        except Exception as exc:  # shown in the view; the next run can retry
            logger.exception(f"Knowledge indexing of {project.slug} failed")
            with self._lock:
                state.errors.append(str(exc) or type(exc).__name__)
        finally:
            db.close()
            with self._lock:
                state.running, state.current = False, None
                state.finished_at = datetime.now(timezone.utc)


ingestion_tracker = IngestionTracker()
