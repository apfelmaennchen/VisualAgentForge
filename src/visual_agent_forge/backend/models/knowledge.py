from sqlalchemy import Column, Integer, String, Text, Index
from visual_agent_forge.backend.models import Base

class ChunkModel(Base):
    __tablename__ = "chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_path = Column(String, nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    header_path = Column(String, nullable=True)
    content = Column(Text, nullable=False)

    # Behält SQLite-FTS/sqlite-vec Kompatibilität für direkte Raw-SQL Injektionen
    __table_args__ = (
        Index("idx_file_chunk", "file_path", "chunk_index"),
    )