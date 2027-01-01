from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, Text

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
    language = Column(String, nullable=True)  # ISO code (services/knowledge/language.py), None if unclear
    # How it was cleaned and cut (ingestor.chunking); another one than VAF's
    # current makes the file count as changed. None: indexed before VAF kept it
    chunking = Column(String, nullable=True)
    indexed_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class KnowledgeSource(Base):
    """Where a knowledge file came from: the URL a page or a document was
    taken from (knowledge_add, the globe icon, `vaf knowledge add`). Apart
    from KnowledgeFile, which indexing rewrites: a rebuild keeps it, only
    deleting the file (or replacing it by an upload) ends it. A downloaded
    PDF has no other trace of its link."""

    __tablename__ = "knowledge_sources"

    file_path = Column(String, primary_key=True)  # relative to the knowledge folder
    url = Column(Text, nullable=False)
    retrieved_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class KnowledgePlaceholder(Base):
    """A source that could not be loaded (a paywall, a 403, a page without
    text), kept where its file belongs until the person uploads it: the URL
    stays with the file then. Made by knowledge_add with
    placeholder_if_failed (Collect sources), ended by the file's upload or
    any later load of the URL."""

    __tablename__ = "knowledge_placeholders"

    url = Column(Text, primary_key=True)
    folder = Column(String, nullable=False, default="")  # relative to the knowledge folder
    title = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class KnowledgeIndex(Base):
    """The one record of how the index's vectors were made (see
    services/knowledge/vector_index.py): vectors of another model, size or
    format cannot be compared with them."""

    __tablename__ = "knowledge_index"

    id = Column(Integer, primary_key=True)  # always 1
    embedding_model = Column(String, nullable=False)
    dim = Column(Integer, nullable=False)
    vector_format = Column(String, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class KnowledgeMetadata(Base):
    """What a knowledge file is, as a person checked it: title, authors,
    year, where it appeared (Knowledge › Files, the pencil). Bibliography
    takes these instead of a model's reading of the first chunks, and marks
    a file it found something odd about ('attention') for that person,
    without them leaving its review. Moves with the file, gone with it."""

    __tablename__ = "knowledge_metadata"

    file_path = Column(String, primary_key=True)  # relative to the knowledge folder
    # Set once a person saved the fields: Bibliography reads them as they are
    edited = Column(Boolean, nullable=False, default=False)
    title = Column(Text, nullable=True)
    authors = Column(Text, nullable=True)  # JSON list of names
    year = Column(String, nullable=True)
    published_in = Column(Text, nullable=True)
    kind = Column(String, nullable=True)
    doi = Column(String, nullable=True)
    attention = Column(Text, nullable=True)  # why a flow wants a look; None: nothing
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
