"""
Visual Agent Forge - Placeholders for Sources not Loaded
========================================================
A source a flow could not load (a paywall, a 403, a page without text)
waits as a placeholder in the folder its file belongs in: the Knowledge
view lists it there with its URL and error, and the file the person
downloads by hand is uploaded into it, so the URL stays with the file
(sources.py). Before, the URL was only in the flow run's red boxes, and a
file uploaded by hand had no source.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from datetime import timezone
from pathlib import Path

from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import KnowledgePlaceholder
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import sources
from visual_agent_forge.schemas.knowledge import KnowledgePlaceholderInfo


def note(project: ProjectContext, url: str, folder: str, title: str | None, error: str) -> None:
    """`url` could not be loaded into `folder` (an older placeholder of the
    same URL is replaced: the newer folder and error count)."""
    db = get_session_by_path(project.db_path)
    try:
        _drop(db, url)
        db.add(KnowledgePlaceholder(url=url.strip(), folder=folder.strip("/"),
                                    title=(title or "").strip() or None, error=error[:1000]))
        db.commit()
    finally:
        db.close()


def listed(project: ProjectContext, folder: str = "") -> list[KnowledgePlaceholderInfo]:
    """The placeholders in `folder` and its sub-folders, oldest first."""
    db = get_session_by_path(project.db_path)
    try:
        rows = db.query(KnowledgePlaceholder).order_by(KnowledgePlaceholder.created_at).all()
    finally:
        db.close()
    folder = folder.strip("/")
    # SQLite gives the time back without its zone; it was written in UTC
    return [KnowledgePlaceholderInfo(url=r.url, folder=r.folder, title=r.title, error=r.error,
                                     created_at=r.created_at.replace(tzinfo=r.created_at.tzinfo or timezone.utc))
            for r in rows if not folder or r.folder == folder or r.folder.startswith(f"{folder}/")]


def fill(project: ProjectContext, url: str, path: str) -> None:
    """The file `path` (relative to knowledge/) is the one `url` could not
    give: it gets the URL as its source, the placeholder ends."""
    path = path.strip("/")
    if not path or ".." in Path(path).parts or not (Path(project.knowledge_dir) / path).is_file():
        raise ValueError(f"'{path}' is not a file in the knowledge folder.")
    if not _find(project, url):
        raise ValueError(f"No placeholder for {url}.")
    sources.remember(project, path, url)  # ends the placeholder too


def remove(project: ProjectContext, url: str) -> bool:
    db = get_session_by_path(project.db_path)
    try:
        gone = _drop(db, url)
        db.commit()
        return gone
    finally:
        db.close()


def remove_in_folder(db: Session, folder: str) -> None:
    """A deleted folder takes its placeholders along (no commit)."""
    for row in db.query(KnowledgePlaceholder).all():
        if row.folder == folder or row.folder.startswith(f"{folder}/"):
            db.delete(row)


def _drop(db: Session, url: str) -> bool:
    """Deletes the placeholder of this URL in either spelling (no commit)."""
    wanted = sources.same_url(url)
    found = False
    for row in db.query(KnowledgePlaceholder).all():
        if sources.same_url(row.url) == wanted:
            db.delete(row)
            found = True
    return found


def _find(project: ProjectContext, url: str) -> bool:
    wanted = sources.same_url(url)
    return any(sources.same_url(p.url) == wanted for p in listed(project))
