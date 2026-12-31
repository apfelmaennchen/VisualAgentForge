"""
Visual Agent Forge - Knowledge Base Schemas
===========================================
Contract of the knowledge endpoints the Knowledge view uses: index status of
the files in knowledge/, (re)indexing with progress, the chunks of a file and
search results with the scores of both halves of the hybrid search. Shared
by the backend and the frontend KnowledgeClient (pydantic + stdlib only).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# Files the ingestor can convert (PDF: pymupdf4llm, scans via OCR; OpenDocument
# text, spreadsheets, presentations: odf_reader; Word, PowerPoint, Excel, CSV,
# HTML and e-books: markitdown). Legacy .doc/.ppt would need LibreOffice: not supported
SUPPORTED_SUFFIXES = (
    ".md", ".txt", ".pdf", ".docx", ".odt", ".pptx", ".odp", ".xlsx", ".xls", ".ods", ".csv",
    ".html", ".htm", ".epub",
)

# queued: a rebuild is running and has not reached the file yet
# outside: a link to a file outside the knowledge folder (not indexed)
FileStatus = Literal["indexed", "queued", "changed", "not_indexed", "failed", "unsupported", "outside", "missing"]


# What a document is, as Bibliography's model and the metadata dialog name it
DOCUMENT_KINDS = ("paper", "book", "chapter", "report", "article", "web page", "other")


class FileMetadata(BaseModel):
    """A knowledge file's bibliographic data as a person checked it, and a
    flow's note asking for a look."""

    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: str | None = None
    published_in: str | None = Field(default=None, description="Journal, book, conference, publisher or website")
    doi: str | None = Field(default=None, description="10.…, without https://doi.org/")
    kind: str | None = Field(default=None, description="One of " + ", ".join(DOCUMENT_KINDS))
    edited: bool = Field(default=False, description="Saved by a person: Bibliography takes it as it is")
    attention: str | None = Field(default=None, description="Why a flow asks for a look (Bibliography's check)")


class SaveMetadataRequest(BaseModel):
    """The fields of the metadata dialog; empty ones are saved empty. Saving
    ends the file's 'needs attention'."""

    path: str = Field(..., description="Relative to knowledge/, e.g. 'ontology/primer.pdf'")
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: str | None = None
    published_in: str | None = None
    doi: str | None = None
    kind: str | None = None
    url: str | None = Field(default=None, description="Where the file came from; empty: none")


class FilePathRequest(BaseModel):
    path: str = Field(..., description="Relative to knowledge/, e.g. 'ontology/primer.pdf'")


class KnowledgeFileInfo(BaseModel):
    path: str = Field(..., description="Relative to the knowledge folder, e.g. 'contracts/a.pdf'")
    status: FileStatus
    size: int = Field(default=0, description="Bytes on disk (0 for a missing file)")
    modified_at: datetime | None = None
    indexed_at: datetime | None = Field(default=None, description="None: not indexed or indexed before VAF kept track")
    chunks: int = 0
    error: str | None = None
    source: str | None = Field(default=None, description="The URL the file was taken from, if it came from one")
    metadata: FileMetadata | None = Field(default=None, description="Checked data or a flow's note, if any")


class KnowledgeCounts(BaseModel):
    files: int = 0
    indexed: int = 0
    queued: int = 0
    changed: int = 0
    not_indexed: int = 0
    failed: int = 0
    unsupported: int = 0
    outside: int = 0
    missing: int = 0
    chunks: int = 0


class IngestionState(BaseModel):
    """The (last) indexing run of a project in this process."""

    folder: str = Field(default="", description="'' for the whole knowledge folder")
    force: bool = False
    running: bool = False
    total: int = 0
    done: int = 0
    current: str | None = None
    indexed: int = 0
    skipped: int = Field(default=0, description="Unchanged files (not re-indexed)")
    removed: int = Field(default=0, description="Files gone from disk, removed from the index")
    errors: list[str] = Field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None


class KnowledgePlaceholderInfo(BaseModel):
    """A source that could not be loaded, waiting in its folder for the file
    the person downloads by hand (services/knowledge/placeholders.py)."""

    url: str
    folder: str = Field(default="", description="Relative to the knowledge folder, '' for the top")
    title: str | None = None
    error: str | None = Field(default=None, description="Why it could not be loaded, e.g. '403 Forbidden'")
    created_at: datetime | None = None


class MoveFileRequest(BaseModel):
    """A file of knowledge/ into another folder, its index entries and
    source URL along (nothing is indexed again)."""

    path: str = Field(..., description="Relative to knowledge/, e.g. 'sources/primer.pdf'")
    folder: str = Field(..., description="Folder of knowledge/ to move it to, '' for the top")


class MoveFileResponse(BaseModel):
    path: str = Field(..., description="The new path, relative to knowledge/")


class FolderInfo(BaseModel):
    """A folder of knowledge/ ('' is the folder itself) with the files in it
    and its sub-folders."""

    path: str
    files: int = 0
    pending: int = Field(default=0, description="Files an index update would change (new, changed, failed, deleted)")
    not_loaded: int = Field(default=0, description="Placeholders of sources not loaded, waiting for their file")


class KnowledgeStatus(BaseModel):
    folder: str = ""
    folders: list[str] = Field(default_factory=list, description="All sub-folders, e.g. 'contracts/2026'")
    folder_infos: list[FolderInfo] = Field(default_factory=list, description="knowledge/ and every sub-folder")
    files: list[KnowledgeFileInfo] = Field(default_factory=list)
    placeholders: list[KnowledgePlaceholderInfo] = Field(
        default_factory=list, description="Sources not loaded in this folder and below, waiting for their file"
    )
    counts: KnowledgeCounts = Field(default_factory=KnowledgeCounts)
    ingestion: IngestionState | None = None
    embeddings_model: str = ""
    rerank: str = Field(default="off", description="VAF_KNOWLEDGE_RERANK: off, model, decision or reranker")


class IndexRequest(BaseModel):
    folder: str = Field(default="", description="Sub-folder of knowledge/, '' for all")
    force: bool = Field(default=False, description="Re-index unchanged files too")


class ChunkView(BaseModel):
    id: int
    chunk_index: int
    header_path: str | None = None
    content: str


class FileChunks(BaseModel):
    path: str
    source: str | None = Field(default=None, description="The URL the file was taken from, if it came from one")
    chunks: list[ChunkView] = Field(default_factory=list)


class SearchRequest(BaseModel):
    query: str
    sub_path: str | None = None
    limit: int = Field(default=5, ge=1, le=50)
    rerank: bool = Field(
        default=False, description="Let a model reorder the best candidates (experimental, costs seconds)"
    )
    rerank_with: Literal["model", "decision", "reranker"] = Field(
        default="model",
        description="model: the chat model scores each passage 0-10 (VAF_RERANK_MODEL) · decision: System One "
        "answers 'does it answer the question?' per passage (VAF_DECISION_MODEL) · reranker: a dedicated "
        "reranking model scores each passage by P(yes) (VAF_RERANKER_MODEL)",
    )


class SearchHit(BaseModel):
    """One result of the hybrid search: Reciprocal Rank Fusion of the vector
    rank and the full-text (BM25) rank; a side that did not find the chunk
    has no rank."""

    chunk_id: int
    file_path: str
    chunk_index: int | None = None
    header_path: str | None = None
    content: str
    rrf_score: float
    distance: float | None = None
    source: str | None = Field(default=None, description="The URL the file was taken from, if it came from one")
    rank_vec: int | None = None
    rank_fts: int | None = None
    rerank_score: float | None = Field(default=None, description="0-10 from the reranking model, if reranked")
    rank_before: int | None = Field(default=None, description="Place in the hybrid search before reranking")


class UploadResult(BaseModel):
    saved: list[str] = Field(default_factory=list, description="Paths relative to knowledge/")
    replaced: list[str] = Field(default_factory=list, description="Of those, files that existed before")
    beside: list[str] = Field(default_factory=list, description="Files of the same name from another source: "
                                                                "they stay, the new one got a free name")


class AddWorkFileRequest(BaseModel):
    """A file of the work folder (e.g. one attached in the chat) copied
    into knowledge/ and indexed in the background."""

    path: str = Field(..., description="Relative to the work folder, e.g. 'trico/offer.pdf'")
    folder: str = Field(default="", description="Folder of knowledge/ to put it in, '' for the top")


# Where web pages added to the knowledge base go by default
WEB_FOLDER = "web"


class AddWebPageRequest(BaseModel):
    """A web page loaded, kept as Markdown with its headings in knowledge/
    and indexed in the background. Wikipedia articles come from Wikipedia's
    API with their tables and infobox."""

    url: str = Field(..., description="http(s) URL, e.g. 'https://de.wikipedia.org/wiki/Apollo_11'")
    folder: str = Field(default=WEB_FOLDER, description="Folder of knowledge/ to put it in")


class AddWebPageResponse(BaseModel):
    path: str = Field(..., description="Relative to knowledge/, e.g. 'web/Apollo 11.md'")
    title: str
    source: str = Field(..., description="The page's URL (for Wikipedia: the article)")
    wikipedia: bool = False
    characters: int = Field(default=0, description="Length of the text kept")
    replaced: bool = Field(default=False, description="A page of the same title was there and is replaced")
    indexing: bool = Field(..., description="An index update started; False: one is running, the file is indexed right after it")


class AddWorkFileResponse(BaseModel):
    path: str = Field(..., description="Relative to knowledge/")
    replaced: bool = False
    indexing: bool = Field(..., description="An index update started; False: one is running, the file is indexed right after it")
