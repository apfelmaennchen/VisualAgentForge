"""
Visual Agent Forge - Knowledge Index Status
===========================================
What the Knowledge view shows: the folders of knowledge/, every file with its
index status (indexed, changed since, not indexed, failed, unsupported, a link
to a file outside knowledge/, or still in the index although the file is
gone), the chunks of a file, and the
indexing run of each project with its progress.

Synchronous functions; call them from a worker thread.
"""

from __future__ import annotations

import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func, text

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile, KnowledgeSource
from visual_agent_forge.backend.services.knowledge.ingestor import (
    KnowledgeIngestor,
    current_chunking,
    forget_file,
    points_outside,
)
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import file_metadata, placeholders, sources
from visual_agent_forge.backend.services.knowledge.knowledge_service import get_chunks_for_file, normalize_sub_path
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import (
    KnowledgePlaceholderInfo,
    SUPPORTED_SUFFIXES,
    ChunkView,
    FileChunks,
    FolderInfo,
    IngestionState,
    KnowledgeCounts,
    KnowledgeFileInfo,
    KnowledgeStatus,
    UploadResult,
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


PENDING = ("queued", "changed", "not_indexed", "failed", "missing")


def file_statuses(project: ProjectContext, folder: str = "") -> tuple[list[KnowledgeFileInfo], KnowledgeCounts]:
    """The files of `folder` (with its sub-folders) and their counts."""
    _, relative = resolve_folder(project, folder)
    prefix = f"{relative}/" if relative else ""
    files = [f for f in all_file_statuses(project) if f.path.startswith(prefix)]
    return files, count_files(files)


def count_files(files: list[KnowledgeFileInfo]) -> KnowledgeCounts:
    counts = KnowledgeCounts(files=len(files), chunks=sum(f.chunks for f in files))
    for info in files:
        setattr(counts, info.status, getattr(counts, info.status) + 1)
    return counts


def folder_infos(folders: list[str], files: list[KnowledgeFileInfo],
                 waiting: list[KnowledgePlaceholderInfo] | None = None) -> list[FolderInfo]:
    infos = []
    for folder in ["", *folders]:
        prefix = f"{folder}/" if folder else ""
        inside = [f for f in files if f.path.startswith(prefix)]
        infos.append(FolderInfo(path=folder, files=len(inside),
                                pending=sum(1 for f in inside if f.status in PENDING),
                                not_loaded=sum(1 for p in waiting or []
                                               if not folder or f"{p.folder}/".startswith(prefix))))
    return infos


def all_file_statuses(project: ProjectContext) -> list[KnowledgeFileInfo]:
    """Every file of knowledge/ (and every indexed file gone from it). While
    a rebuild runs, the files it has not reached yet are "queued", not
    "indexed": their chunks are about to be replaced."""
    base = Path(project.knowledge_dir)
    rebuild = ingestion_tracker.get(project.id)
    if rebuild is not None and not (rebuild.running and rebuild.force):
        rebuild = None
    rebuild_prefix = f"{rebuild.folder}/" if rebuild and rebuild.folder else ""
    target = base
    current = current_chunking()

    db = get_session_by_path(project.db_path)
    try:
        records = {r.file_path: r for r in db.query(KnowledgeFile).all()}
        urls = sources.of(db)
        checked = file_metadata.of(db)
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
            if points_outside(path, base):
                status = "outside"
            elif path.suffix.lower() not in SUPPORTED_SUFFIXES:
                status = "unsupported"
            elif record is not None and record.error:
                status = "failed"
            elif record is not None:
                # The file, or how VAF cleans and cuts files, changed since
                changed = (record.size != stat.st_size or record.mtime != stat.st_mtime
                           or record.chunking != current)
                status = "changed" if changed else "indexed"
            else:
                # Indexed before VAF kept track: chunks, but no record
                status = "indexed" if chunks else "not_indexed"
            if (rebuild and status not in ("unsupported", "outside") and rel.startswith(rebuild_prefix)
                    and not (record and _utc(record.indexed_at) >= rebuild.started_at)):
                status = "queued"
            infos[rel] = KnowledgeFileInfo(
                path=rel,
                status=status,
                size=stat.st_size,
                modified_at=modified,
                indexed_at=_utc(record.indexed_at) if record else None,
                chunks=chunks,
                error=record.error if record else None,
                source=urls.get(rel),
                metadata=checked.get(rel),
            )
    for rel in set(records) | set(chunk_counts):
        if rel in infos:
            continue
        record = records.get(rel)
        infos[rel] = KnowledgeFileInfo(
            path=rel,
            status="missing",
            indexed_at=_utc(record.indexed_at) if record else None,
            chunks=chunk_counts.get(rel, 0),
            error=record.error if record else None,
            source=urls.get(rel),
        )

    return sorted(infos.values(), key=lambda f: f.path)


def knowledge_status(project: ProjectContext, folder: str = "") -> KnowledgeStatus:
    _, relative = resolve_folder(project, folder)
    prefix = f"{relative}/" if relative else ""
    everything = all_file_statuses(project)
    files = [f for f in everything if f.path.startswith(prefix)]
    folders = list_folders(project)
    waiting = placeholders.listed(project)
    return KnowledgeStatus(
        folder=relative,
        folders=folders,
        folder_infos=folder_infos(folders, everything, waiting),
        files=files,
        placeholders=[p for p in waiting if not relative or f"{p.folder}/".startswith(prefix)],
        counts=count_files(files),
        ingestion=ingestion_tracker.get(project.id),
        embeddings_model=settings.DEFAULT_EMBEDDINGS_MODEL,
        rerank=settings.KNOWLEDGE_RERANK,
    )


def file_chunks(project: ProjectContext, path: str) -> FileChunks:
    relative = normalize_sub_path(path).rstrip("/")
    if not relative or ".." in Path(relative).parts:
        raise KnowledgePathError(f"'{path}' is not a file in the knowledge folder.")
    db = get_session_by_path(project.db_path)
    try:
        chunks = get_chunks_for_file(db, relative)
        return FileChunks(
            path=relative,
            source=sources.of(db, [relative]).get(relative),
            chunks=[
                ChunkView(id=c.id, chunk_index=c.chunk_index, header_path=c.header_path, content=c.content)
                for c in chunks
            ],
        )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Files and folders
# ---------------------------------------------------------------------------


def _check_name(name: str) -> str:
    """A plain file or folder name: no path, not hidden."""
    clean = Path(str(name or "").replace("\\", "/")).name.strip()
    if not clean or clean.startswith(".") or clean in IGNORED_FOLDERS:
        raise KnowledgePathError(f"'{name}' is not allowed as a name.")
    return clean


def _file_path(project: ProjectContext, path: str) -> tuple[Path, str]:
    """(absolute, relative) path of a file inside knowledge/ (may not exist)."""
    base = Path(project.knowledge_dir).resolve()
    relative = normalize_sub_path(path).rstrip("/")
    target = (base / relative).resolve()
    if not relative or not target.is_relative_to(base) or target == base or _hidden(target.relative_to(base).parts):
        raise KnowledgePathError(f"'{path}' is not a file in the knowledge folder.")
    return target, target.relative_to(base).as_posix()


def _not_while_indexing(project: ProjectContext) -> None:
    state = ingestion_tracker.get(project.id)
    if state is not None and state.running:
        raise IngestionBusy("Wait until the indexing run has finished.")


def _free_name(project: ProjectContext, target: Path, relative: str, name: str, url: str | None) -> str:
    """The name to save under. A file of that name from another source
    stays: publishers call many PDFs 'article.pdf', and the second one
    replaced the first with its index and URL, unseen in a flow. Replaced
    is only a file of the same source, or one without a URL by one without
    (a new version of your own file); else 'article (arxiv.org).pdf'."""
    if not (target / name).exists():
        return name
    rel = f"{relative}/{name}" if relative else name
    db = get_session_by_path(project.db_path)
    try:
        record = db.get(KnowledgeSource, rel)
    finally:
        db.close()
    stored = record.url if record else None
    if (stored is None and url is None) or (stored and url and sources.same_url(stored) == sources.same_url(url)):
        return name
    stem, suffix = (name.rsplit(".", 1)[0], "." + name.rsplit(".", 1)[1]) if "." in name.strip(".") else (name, "")
    host = urlparse(url).netloc.lower().removeprefix("www.") if url else ""
    base = f"{stem} ({host})" if host else stem
    for n in range(1 if host else 2, 1000):
        candidate = f"{base}{'' if n == 1 else f' {n}'}{suffix}"
        if not (target / candidate).exists():
            return candidate
    raise KnowledgePathError(f"No free name for '{name}' in knowledge/{relative}.")


def save_uploads(project: ProjectContext, folder: str, files: list[tuple[str, bytes]],
                 url: str | None = None) -> UploadResult:
    """Saves uploaded files into `folder` (`url`: where they came from). A
    file of the same name is replaced only by one of the same source (see
    _free_name); else the new one gets a free name and both stay, the old
    one named in `beside`. The next index update sees a replaced file as
    changed."""
    Path(project.knowledge_dir).mkdir(parents=True, exist_ok=True)
    target, relative = resolve_folder(project, folder)
    result = UploadResult()
    for name, content in files:
        wanted = _check_name(name)
        clean = _free_name(project, target, relative, wanted, url)
        if clean != wanted:
            result.beside.append(f"{relative}/{wanted}" if relative else wanted)
        path = target / clean
        rel = f"{relative}/{clean}" if relative else clean
        if path.exists():
            if not path.is_file():
                raise KnowledgePathError(f"'{rel}' is a folder.")
            result.replaced.append(rel)
        path.write_bytes(content)
        result.saved.append(rel)
    if result.replaced:
        # An upload in place of a downloaded file: the old URL is not its source
        # (knowledge_add and the web import set the new one after saving)
        db = get_session_by_path(project.db_path)
        try:
            sources.forget(db, result.replaced)
            db.commit()
        finally:
            db.close()
    if result.saved:
        logger.info(f"Knowledge: uploaded {', '.join(result.saved)} ({project.slug}).")
    return result


def upload_from(project: ProjectContext, folder: str, name: str, content: bytes, url: str) -> UploadResult:
    """An upload with the URL it came from (downloaded by hand: a login, a
    captcha; or a placeholder's file): saved like any upload, the URL kept
    as its source, a placeholder for it ends. Raises KnowledgePathError for
    a URL that is no web address or has a file already."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise KnowledgePathError(f"'{url}' is not a web address (http:// or https://).")
    _, relative = resolve_folder(project, folder)
    wanted = _check_name(name)
    have = sources.known(project, url)
    # The same file again (a newer version of that source) replaces it
    if have and have != (f"{relative}/{wanted}" if relative else wanted):
        raise KnowledgePathError(f"{url} is in the knowledge base already, as knowledge/{have}. "
                                 "To take it again, delete that file first.")
    result = save_uploads(project, folder, [(name, content)], url=url)
    sources.remember(project, result.saved[0], url)
    return result


def add_work_file(project: ProjectContext, path: str, folder: str = "",
                  url: str | None = None) -> tuple[UploadResult, bool]:
    """Copies a file of the work folder into `folder` of knowledge/ and
    starts an index update of that folder in the background: the chat that
    attached the file reads it directly meanwhile; later chats and flows
    find it by search. (result, whether indexing started; False: a run is
    going on, the file's folder is indexed right after it.)"""
    root = Path(project.workbench_dir).resolve()
    source = (root / str(path or "").replace("\\", "/").strip("/")).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        raise KnowledgePathError(f"No work file '{path}'.")
    if source.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise KnowledgePathError(
            f"'{source.name}' would not be searchable: the knowledge base indexes {', '.join(SUPPORTED_SUFFIXES)}.")
    result = save_uploads(project, folder, [(source.name, source.read_bytes())], url=url)
    return result, ingestion_tracker.start_or_queue(project, folder)


def delete_file(project: ProjectContext, path: str) -> None:
    """Deletes a file and takes it out of the index at once (also a file
    that is only left in the index)."""
    _not_while_indexing(project)
    target, relative = _file_path(project, path)
    if target.is_dir():
        raise KnowledgePathError(f"'{relative}' is a folder.")
    db = get_session_by_path(project.db_path)
    try:
        known = db.get(KnowledgeFile, relative) is not None or db.query(ChunkModel.id).filter(
            ChunkModel.file_path == relative).first() is not None
        if not target.exists() and not known:
            raise KnowledgePathError(f"'{relative}' does not exist.")
        forget_file(db, relative)
        db.commit()
    finally:
        db.close()
    target.unlink(missing_ok=True)
    logger.info(f"Knowledge: deleted {relative} ({project.slug}).")


def move_file(project: ProjectContext, path: str, folder: str) -> str:
    """Moves a file into another folder of knowledge/ and its index entries
    along (chunks, vectors, full text, record, source URL): nothing is cut
    or embedded again. Moved outside VAF, the file counted as deleted and
    new, lost its URL and was indexed again. Returns the new path."""
    _not_while_indexing(project)
    source, relative = _file_path(project, path)
    if not source.is_file():
        raise KnowledgePathError(f"'{relative}' is not a file in the knowledge folder.")
    target_dir, target_folder = resolve_folder(project, folder)
    current = relative.rsplit("/", 1)[0] if "/" in relative else ""
    if target_folder == current:
        raise KnowledgePathError(f"'{relative}' is in {target_folder or 'knowledge/'} already.")
    new = f"{target_folder}/{source.name}" if target_folder else source.name
    target = target_dir / source.name
    if target.exists():
        raise KnowledgePathError(f"knowledge/{target_folder or ''} has a file named '{source.name}' already; "
                                 "delete or rename one of them first.")
    # A rename keeps the modification time, so the record still matches
    # the file and it stays "indexed"
    shutil.move(str(source), str(target))
    db = get_session_by_path(project.db_path)
    try:
        conn = db.connection()
        moved = {"old": relative, "new": new}
        for table in ("chunks", "chunks_tri", "knowledge_files", "knowledge_sources", "knowledge_metadata"):
            conn.execute(text(f"UPDATE {table} SET file_path = :new WHERE file_path = :old"), moved)
        # The vector table exists once the first file was embedded. By
        # chunk_id: sqlite-vec 0.1.9 refuses an UPDATE that selects rows by
        # a metadata column ("expected int8, but a float32 vector")
        if conn.execute(text("SELECT 1 FROM sqlite_master WHERE name = 'vec_chunks'")).first():
            ids = [row[0] for row in conn.execute(text("SELECT id FROM chunks WHERE file_path = :new"), moved)]
            if ids:
                conn.execute(text("UPDATE vec_chunks SET file_path = :new WHERE chunk_id = :id"),
                             [{"new": new, "id": cid} for cid in ids])
        db.commit()
    except Exception:
        db.rollback()
        shutil.move(str(target), str(source))  # the file back to where the index has it
        raise
    finally:
        db.close()
    logger.info(f"Knowledge: moved {relative} to {new} ({project.slug}).")
    return new


def create_folder(project: ProjectContext, path: str) -> str:
    base = Path(project.knowledge_dir).resolve()
    parts = [_check_name(part) for part in normalize_sub_path(path).strip("/").split("/") if part]
    if not parts or ".." in parts:
        raise KnowledgePathError(f"'{path}' is not a valid folder name.")
    target = base.joinpath(*parts)
    if target.exists():
        raise KnowledgePathError(f"'{'/'.join(parts)}' exists already.")
    target.mkdir(parents=True)
    logger.info(f"Knowledge: created folder {'/'.join(parts)} ({project.slug}).")
    return "/".join(parts)


def delete_folder(project: ProjectContext, path: str) -> int:
    """Deletes a sub-folder with everything in it and takes its files out of
    the index; returns the number of files removed from the index."""
    _not_while_indexing(project)
    target, relative = resolve_folder(project, path)
    if not relative:
        raise KnowledgePathError("The knowledge folder itself cannot be deleted.")
    prefix = f"{relative}/"
    db = get_session_by_path(project.db_path)
    try:
        known = {r.file_path for r in db.query(KnowledgeFile.file_path).all()}
        known |= {c.file_path for c in db.query(ChunkModel.file_path).distinct().all()}
        forgotten = [p for p in known if p.startswith(prefix)]
        for rel in forgotten:
            forget_file(db, rel)
        placeholders.remove_in_folder(db, relative)
        db.commit()
    finally:
        db.close()
    shutil.rmtree(target)
    logger.info(f"Knowledge: deleted folder {relative} with {len(forgotten)} indexed files ({project.slug}).")
    return len(forgotten)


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
        # Folders a file was added to while a run went on: a run reads its
        # file list when it starts, so they get a run of their own after it
        self._queued: dict[str, tuple[ProjectContext, list[str]]] = {}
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
        # A thread of its own, not the event loop's executor: callers run in
        # worker threads too (adding a work file or a web page), where there
        # is no event loop. Not a daemon: a shutdown waits for the file
        # being indexed, as the executor did
        threading.Thread(target=self._run, args=(project, state), name=f"knowledge-index-{project.slug}").start()
        return state.model_copy()

    def start_or_queue(self, project: ProjectContext, folder: str) -> bool:
        """An update of `folder` for a file just added: started now (True),
        or, while a run goes on, queued to run right after it (False)."""
        try:
            self.start(project, folder, False)
            return True
        except IngestionBusy:
            with self._lock:
                _, folders = self._queued.setdefault(project.id, (project, []))
                if folder not in folders:
                    folders.append(folder)
                current = self._states.get(project.id)
                if current is not None and current.running:
                    return False
            # The run ended in between: nothing will pick the folder up
            self._start_queued(project.id)
            return False

    def _start_queued(self, project_id: str) -> None:
        """Starts the next queued folder's run, if any and nothing runs."""
        with self._lock:
            entry = self._queued.get(project_id)
            if not entry or not entry[1]:
                self._queued.pop(project_id, None)
                return
            project, folders = entry
            folder = folders.pop(0)
            if not folders:
                self._queued.pop(project_id, None)
        try:
            self.start(project, folder, False)
            logger.info(f"Knowledge: indexing knowledge/{folder or ''} for files added during the last run "
                        f"({project.slug}).")
        except IngestionBusy:
            # Another run started meanwhile (the UI): after that one
            with self._lock:
                _, rest = self._queued.setdefault(project_id, (project, []))
                if folder not in rest:
                    rest.insert(0, folder)
        except Exception:
            logger.exception(f"Knowledge: queued indexing of knowledge/{folder} could not start")
            self._start_queued(project_id)

    def _run(self, project: ProjectContext, state: IngestionState) -> None:
        def progress(done: int, total: int, current: str | None) -> None:
            with self._lock:
                state.done, state.total, state.current = done, total, current

        db = get_session_by_path(project.db_path)
        try:
            result = KnowledgeIngestor(db).ingest_directory(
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
            self._start_queued(project.id)


ingestion_tracker = IngestionTracker()
