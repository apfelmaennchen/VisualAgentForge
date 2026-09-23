from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Integer, Index, String, Text

from visual_agent_forge.backend.models import Base


class ChunkModel(Base):
    __tablename__ = "chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_path = Column(String, nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    header_path = Column(String, nullable=True)
    content = Column(Text, nullable=False)

    # Keeps SQLite FTS / sqlite-vec compatible with the raw SQL inserts
    __table_args__ = (
        Index("idx_file_chunk", "file_path", "chunk_index"),
    )


class KnowledgeFile(Base):
    """One indexing attempt per knowledge file: when, the file's size and
    modification time at that moment (to find changed files) and the error
    if it failed. Files indexed before this table existed have chunks but
    no row."""

    __tablename__ = "knowledge_files"

    file_path = Column(String, primary_key=True)  # relative to the knowledge folder
    size = Column(Integer, nullable=False, default=0)
    mtime = Column(Float, nullable=False, default=0.0)
    chunks = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=True)
    indexed_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
