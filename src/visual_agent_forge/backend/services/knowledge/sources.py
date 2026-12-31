"""
Visual Agent Forge - Sources of Knowledge Files
===============================================
The URL each knowledge file was taken from, for the search hits, the
knowledge view and a dossier's references: a page saved as Markdown names
it in its first lines only (one chunk of many), a downloaded document
nowhere. Set when a URL is added, gone when the file is deleted or
replaced by an upload.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag

from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import KnowledgePlaceholder, KnowledgeSource
from visual_agent_forge.backend.schemas.project import ProjectContext


def remember(project: ProjectContext, path: str, url: str) -> None:
    """`path` (relative to knowledge/) came from `url` (replaces an older one)."""
    db = get_session_by_path(project.db_path)
    try:
        record = db.get(KnowledgeSource, path) or KnowledgeSource(file_path=path)
        record.url, record.retrieved_at = url, datetime.now(timezone.utc)
        db.add(record)
        # The URL has its file now: a placeholder waiting for it ends
        # (loaded on a later try, or its file uploaded by hand)
        wanted = same_url(url)
        for waiting in db.query(KnowledgePlaceholder).all():
            if same_url(waiting.url) == wanted:
                db.delete(waiting)
        db.commit()
    finally:
        db.close()


def forget(db: Session, paths: Iterable[str]) -> None:
    """These files no longer come from their URL (no commit)."""
    paths = list(paths)
    if paths:
        db.query(KnowledgeSource).filter(KnowledgeSource.file_path.in_(paths)).delete(synchronize_session=False)


def of(db: Session, paths: Iterable[str] | None = None) -> dict[str, str]:
    """path -> URL, for all files or these."""
    query = db.query(KnowledgeSource.file_path, KnowledgeSource.url)
    if paths is not None:
        query = query.filter(KnowledgeSource.file_path.in_(list(paths)))
    return {path: url for path, url in query.all()}


def same_url(url: str) -> str:
    """The URL as compared: without its #fragment and a trailing slash
    (the same page under both spellings)."""
    return urldefrag(str(url or "").strip())[0].rstrip("/")


def known(project: ProjectContext, url: str) -> str | None:
    """The knowledge file taken from this URL, if one still exists."""
    wanted = same_url(url)
    db = get_session_by_path(project.db_path)
    try:
        rows = db.query(KnowledgeSource.file_path, KnowledgeSource.url).all()
    finally:
        db.close()
    base = Path(project.knowledge_dir)
    for path, stored in rows:
        # A file deleted outside VAF leaves its row: it no longer counts
        if same_url(stored) == wanted and (base / path).is_file():
            return path
    return None


def refuse_known(project: ProjectContext, url: str) -> None:
    """One file per URL: a second copy of a source makes every search hit
    it twice and a dossier count it twice."""
    path = known(project, url)
    if path:
        raise ValueError(f"{url} is in the knowledge base already, as knowledge/{path}. "
                         "To take it again (a newer version), delete that file first.")
