from typing import Optional, List
from pydantic import BaseModel, Field

# --- Ingestion Schemas ---
class IngestDirectoryRequest(BaseModel):
    sub_dir: Optional[str] = Field(
        default=None,
        description="Optionaler Unterordner innerhalb des knowledge-Verzeichnisses (z. B. 'support/pdf')",
        examples=[None, "support/pdf"]
    )

class IngestTaskResponse(BaseModel):
    task_id: str
    message: str
    status: str

# --- Chunk Data Schemas ---

class ChunkBase(BaseModel):
    file_path: str
    chunk_index: int
    header_path: Optional[str] = None
    content: str

class ChunkCreate(ChunkBase):
    pass

class ChunkResponse(ChunkBase):
    id: int

    class Config:
        from_attributes = True

# --- Search Schemas ---

class SearchQuery(BaseModel):
    query: str
    limit: int = Field(default=5, ge=1, le=50)

class SearchResult(BaseModel):
    chunk_id: int
    file_path: str
    header_path: Optional[str]
    content: str
    score: float