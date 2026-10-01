"""
Visual Agent Forge - Knowledge Trigger
======================================
A knowledge trigger starts its flow when a document of a knowledge folder
has been indexed: the flow can then search and read it with the knowledge
tools (summarize it, classify it, note it in a register).

What counts is the document, not the indexing: a document is new when its
path, size and modification time are, so a rebuild of the whole index
(which indexes every file again) starts nothing, and a changed document
starts one run. Read from the index's own table (knowledge_files), so
indexing by `vaf knowledge reindex` counts too.

Call from worker threads (asyncio.to_thread).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import KnowledgeFile
from visual_agent_forge.schemas.flows import FlowTrigger


@dataclass(frozen=True)
class Document:
    path: str  # relative to the knowledge folder, as the knowledge tools take it
    size: int
    mtime: float
    chunks: int
    language: str | None
    indexed_at: datetime

    @property
    def key(self) -> str:
        """Path, size and time: a rebuild indexes the same document again."""
        return f"doc|{self.path}|{self.size}|{self.mtime}"

    def values(self) -> dict[str, Any]:
        path = PurePosixPath(self.path)
        folder = "" if str(path.parent) == "." else str(path.parent)  # "" = the knowledge folder itself
        return {"path": self.path, "name": path.name, "folder": folder, "language": self.language,
                "chunks": self.chunks, "size": self.size}


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _inside(path: str, folder: str) -> bool:
    return folder == "." or path == folder or path.startswith(folder.rstrip("/") + "/")


def _wanted(path: str, patterns: list[str]) -> bool:
    name = PurePosixPath(path).name.lower()
    return not patterns or any(fnmatch.fnmatch(name, p.lower()) for p in patterns)


def indexed(db_path: Any, trigger: FlowTrigger, since: datetime | None = None, limit: int = 200) -> list[Document]:
    """Documents of the trigger's folder indexed without error (at or after
    `since`), oldest indexing first."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(KnowledgeFile).filter(KnowledgeFile.error.is_(None), KnowledgeFile.chunks > 0)
        if since is not None:
            query = query.filter(KnowledgeFile.indexed_at >= since.astimezone(timezone.utc).replace(tzinfo=None))
        rows = query.order_by(KnowledgeFile.indexed_at.asc(), KnowledgeFile.file_path.asc()).all()
    finally:
        db.close()
    folder = trigger.knowledge or "."
    documents = [
        Document(row.file_path, row.size, row.mtime, row.chunks, row.language, _utc(row.indexed_at))
        for row in rows
        if _inside(row.file_path, folder) and _wanted(row.file_path, trigger.patterns)
    ]
    return documents[:limit] if since is not None else documents
