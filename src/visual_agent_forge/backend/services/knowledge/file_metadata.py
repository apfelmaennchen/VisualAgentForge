"""
Visual Agent Forge - Metadata of Knowledge Files
================================================
Title, authors, year and where a document appeared, as a person checked
them in Knowledge › Files, and a flow's note that a file needs a look.
Bibliography reads a document's first chunks with a model; for a file
whose data a person saved it takes these instead (no model call, no
'no title found' every run). Its check marks the files it found odd
instead of making the person fix them inside its review: the chunks are
in Knowledge › Files, next to the fields.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import KnowledgeMetadata
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import sources
from visual_agent_forge.schemas.knowledge import DOCUMENT_KINDS, FileMetadata, SaveMetadataRequest


def _info(row: KnowledgeMetadata) -> FileMetadata:
    return FileMetadata(title=row.title, authors=json.loads(row.authors or "[]"), year=row.year,
                        published_in=row.published_in, doi=row.doi, kind=row.kind, edited=bool(row.edited),
                        attention=row.attention)


def of(db: Session, paths: Iterable[str] | None = None) -> dict[str, FileMetadata]:
    """path -> metadata, for all files that have any, or these."""
    query = db.query(KnowledgeMetadata)
    if paths is not None:
        query = query.filter(KnowledgeMetadata.file_path.in_(list(paths)))
    return {row.file_path: _info(row) for row in query.all()}


def forget(db: Session, paths: Iterable[str]) -> None:
    """The files are gone (no commit)."""
    paths = list(paths)
    if paths:
        db.query(KnowledgeMetadata).filter(KnowledgeMetadata.file_path.in_(paths)).delete(synchronize_session=False)


def _file(project: ProjectContext, path: str) -> str:
    path = str(path or "").strip().strip("/").removeprefix("knowledge/")
    if not path or ".." in Path(path).parts or not (Path(project.knowledge_dir) / path).is_file():
        raise ValueError(f"'{path}' is not a file in the knowledge folder.")
    return path


def _text(value: str | None) -> str | None:
    value = " ".join(str(value or "").split())
    return value or None


def save(project: ProjectContext, req: SaveMetadataRequest) -> FileMetadata:
    """Saves the dialog's fields (the file's needs-attention ends) and its
    URL. Raises ValueError: no such file, an unknown kind, a URL that is no
    web address or has another file already."""
    path = _file(project, req.path)
    kind = _text(req.kind)
    if kind and kind not in DOCUMENT_KINDS:
        raise ValueError(f"Kind '{kind}' is none of {', '.join(DOCUMENT_KINDS)}.")
    url = _text(req.url)
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"'{url}' is not a web address (http:// or https://).")
        have = sources.known(project, url)
        if have and have != path:
            raise ValueError(f"{url} is the source of knowledge/{have} already.")
    db = get_session_by_path(project.db_path)
    try:
        row = db.get(KnowledgeMetadata, path) or KnowledgeMetadata(file_path=path)
        row.title, row.year, row.published_in, row.kind = (_text(req.title), _text(req.year),
                                                           _text(req.published_in), kind)
        row.doi = _text((req.doi or "").strip().removeprefix("https://doi.org/").removeprefix("doi:"))
        row.authors = json.dumps([a for a in (_text(a) for a in req.authors) if a], ensure_ascii=False)
        row.edited, row.attention, row.updated_at = True, None, datetime.now(timezone.utc)
        db.add(row)
        stored = sources.of(db, [path]).get(path)
        if not url:
            sources.forget(db, [path])
        db.commit()
        info = _info(row)
    finally:
        db.close()
    if url and (not stored or sources.same_url(stored) != sources.same_url(url)):
        sources.remember(project, path, url)
    return info


def checked(project: ProjectContext, path: str) -> None:
    """The person looked and all is well: the file's needs-attention ends."""
    path = _file(project, path)
    db = get_session_by_path(project.db_path)
    try:
        row = db.get(KnowledgeMetadata, path)
        if row is not None:
            row.attention = None
            db.commit()
    finally:
        db.close()


def mark(project: ProjectContext, notes: dict[str, str], clear: Iterable[str] = ()) -> tuple[list[str], list[str]]:
    """Sets 'needs attention' with its reason on these files and ends it on
    the `clear` ones (checked again and found fine). (marked, not found)."""
    base = Path(project.knowledge_dir)
    marked, missing = [], []
    db = get_session_by_path(project.db_path)
    try:
        for path, reason in notes.items():
            path = str(path).strip("/").removeprefix("knowledge/")
            if not path or ".." in Path(path).parts or not (base / path).is_file():
                missing.append(path)
                continue
            row = db.get(KnowledgeMetadata, path) or KnowledgeMetadata(file_path=path, edited=False)
            row.attention, row.updated_at = _text(reason) or "check this file", datetime.now(timezone.utc)
            db.add(row)
            marked.append(path)
        others = [str(p).strip("/").removeprefix("knowledge/") for p in clear if p not in notes]
        for row in db.query(KnowledgeMetadata).filter(KnowledgeMetadata.file_path.in_(others)).all():
            row.attention = None
        db.commit()
    finally:
        db.close()
    return marked, missing
