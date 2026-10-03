"""
Visual Agent Forge - Knowledge Indexing
=======================================
Brings the index of the knowledge folder in line with its files: converts
each new or changed file to Markdown (PDFs with pymupdf4llm, OCR for
scanned ones; OpenDocument text, spreadsheets and presentations with
odf_reader; Word, PowerPoint, Excel,
CSV, HTML and e-books with markitdown; Markdown and text as they are),
chunks it, embeds the chunks and writes them to the three index tables
(chunks, full text, vectors). A KnowledgeIngestor lives for one indexing
run and reports the embeddings' real token counts once at its end.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from markitdown import MarkItDown
from pymupdf4llm.helpers import pymupdf_rag
from sqlalchemy import text
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.services.knowledge import embeddings, language, markdown_cleanup, odf_reader, vector_index
from visual_agent_forge.backend.services.knowledge.markdown_chunker import (
    MarkdownChunker,
)
from visual_agent_forge.backend.services.ocr_service import ocr_service
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES

ProgressCallback = Callable[[int, int, "str | None"], None]

# markitdown marks slides with an HTML comment before the title heading
_SLIDE_MARK = re.compile(r"<!--\s*Slide number:\s*(\d+)\s*-->[ \t]*\n?(?:#[ \t]+([^\n]+))?")


def _slide_headings(markdown: str) -> str:
    """The slide number goes into the slide's heading ("# Roadmap (slide 3)",
    "# Slide 4" without a title): the chunks then carry it in their heading
    path, and no chunk holds just the marker."""
    def heading(match: re.Match) -> str:
        number, title = match.group(1), (match.group(2) or "").strip()
        return f"# {title} (slide {number})" if title else f"# Slide {number}\n"
    return _SLIDE_MARK.sub(heading, markdown)


def chunking(target_tokens: int, hard_max_tokens: int, overlap_tokens: int) -> str:
    """How a file is cleaned and cut, as recorded per file: "260/320,
    overlap 80, cleanup 2". A file indexed with another one counts as
    changed, so changing the chunk size or a cleanup rule needs no rebuild:
    the next index update takes these files again."""
    return f"{target_tokens}/{hard_max_tokens}, overlap {overlap_tokens}, cleanup {markdown_cleanup.VERSION}"


def current_chunking() -> str:
    return chunking(settings.DEFAULT_CHUNK_TOKENS, settings.DEFAULT_CHUNK_MAX_TOKENS,
                    settings.DEFAULT_CHUNK_OVERLAP_TOKENS)


@dataclass
class IngestResult:
    total: int = 0
    indexed: int = 0
    skipped: int = 0
    removed: int = 0
    errors: list[str] = field(default_factory=list)


def delete_chunks(db: Session, rel_path: str) -> int:
    """Removes a file's chunks from the three index tables (no commit)."""
    ids = [c.id for c in db.query(ChunkModel.id).filter(ChunkModel.file_path == rel_path).all()]
    if not ids:
        return 0
    db.query(ChunkModel).filter(ChunkModel.id.in_(ids)).delete(synchronize_session=False)
    params = [{"id": cid} for cid in ids]
    conn = db.connection()
    conn.execute(text("DELETE FROM vec_chunks WHERE chunk_id = :id"), params)
    conn.execute(text("DELETE FROM chunks_tri WHERE rowid = :id"), params)
    return len(ids)


def forget_file(db: Session, rel_path: str) -> None:
    """Removes a file from the index: its chunks and its record (no commit)."""
    delete_chunks(db, rel_path)
    db.query(KnowledgeFile).filter(KnowledgeFile.file_path == rel_path).delete()


class KnowledgeIngestor:
    def __init__(
        self,
        db_session: Session,
        embedding_model: str = settings.DEFAULT_EMBEDDINGS_MODEL,
        target_tokens: int | None = None,
        hard_max_tokens: int | None = None,
        overlap_tokens: int | None = None,
    ):
        # The settings as they are now (not when this module was imported):
        # what is recorded per file must match current_chunking()
        target_tokens = settings.DEFAULT_CHUNK_TOKENS if target_tokens is None else target_tokens
        hard_max_tokens = settings.DEFAULT_CHUNK_MAX_TOKENS if hard_max_tokens is None else hard_max_tokens
        overlap_tokens = settings.DEFAULT_CHUNK_OVERLAP_TOKENS if overlap_tokens is None else overlap_tokens
        self.db = db_session
        self.embedding_model = embedding_model
        self.markitdown = MarkItDown()
        self.stats = embeddings.EmbedStats()
        self._full_rebuild = False
        # Seconds of the current file, for its log line
        self._convert_seconds = 0.0
        self._embed_seconds = 0.0
        self.chunker = MarkdownChunker(
            target_tokens=target_tokens,
            hard_max_tokens=hard_max_tokens,
            overlap_tokens=overlap_tokens,
        )
        self.chunking = chunking(target_tokens, hard_max_tokens, overlap_tokens)

    # --- directory -----------------------------------------------------------

    def ingest_directory(
        self,
        target_dir: Path | str,
        sub_path: str | None = None,
        force: bool = False,
        progress: ProgressCallback | None = None,
    ) -> IngestResult:
        """Brings the index of `target_dir` (the knowledge folder), or of its
        `sub_path`, in line with the files: new and changed files are indexed,
        unchanged ones skipped (all with `force`), files gone from disk are
        removed from the index. `progress(done, total, current_file)` is
        called before each file and at the end."""
        base_path = Path(target_dir)
        scan_path = base_path / sub_path if sub_path else base_path
        if not scan_path.exists():
            raise FileNotFoundError(f"Path '{scan_path}' does not exist.")

        files = sorted(
            p for p in scan_path.rglob("*")
            if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
            and not any(part.startswith(".") for part in p.relative_to(base_path).parts)
        )
        result = IngestResult(total=len(files))
        # Every file is indexed again: a new vector index may be started (another
        # embeddings model, vector size or format)
        self._full_rebuild = force and not sub_path
        records = {r.file_path: r for r in self.db.query(KnowledgeFile).all()}
        started = time.monotonic()
        logger.info(f"Knowledge: indexing {sub_path or 'all folders'} ({len(files)} files"
                    f"{', all again' if force else ''}).")

        for done, file_path in enumerate(files):
            rel_path = file_path.relative_to(base_path).as_posix()
            if progress:
                progress(done, len(files), rel_path)
            stat = file_path.stat()
            record = records.get(rel_path)
            if (not force and record is not None and record.error is None and record.chunking == self.chunking
                    and record.size == stat.st_size and record.mtime == stat.st_mtime):
                result.skipped += 1
                continue
            file_started = time.monotonic()
            self._convert_seconds = self._embed_seconds = 0.0
            error = self._ingest_file(file_path, rel_path, stat.st_size, stat.st_mtime)
            if error:
                result.errors.append(f"{rel_path}: {error}")
            else:
                result.indexed += 1
                record = self.db.get(KnowledgeFile, rel_path)
                logger.info(f"Knowledge: indexed {rel_path} ({record.chunks if record else '?'} chunks, "
                            f"{time.monotonic() - file_started:.1f} s: converting "
                            f"{self._convert_seconds:.1f} s, embedding {self._embed_seconds:.1f} s).")

        result.removed = self._remove_missing(base_path, sub_path)
        logger.info(
            f"Knowledge: done in {time.monotonic() - started:.1f} s: {result.indexed} indexed, "
            f"{result.skipped} unchanged, {result.removed} removed, {len(result.errors)} failed."
        )
        if self.stats.chunks:
            logger.info(f"Knowledge: {self.stats.summary()}")
        if progress:
            progress(len(files), len(files), None)
        return result

    def _fit_index(self, dim: int) -> None:
        """New vectors must be comparable with those in the index. If not, a
        full rebuild (all files get new vectors anyway) or an empty index
        starts a new one; otherwise the file fails with a message to rebuild,
        instead of mixing vectors or one sqlite-vec error per file."""
        problem = vector_index.mismatch(self.db, self.embedding_model, dim)
        if problem is None:
            return
        if self._full_rebuild or vector_index.is_empty(self.db):
            vector_index.reset(self.db, self.embedding_model, dim)
            logger.info(f"Knowledge: new vector index for {self.embedding_model} ({dim} values per vector).")
            return
        raise RuntimeError(f"{problem}. {vector_index.REBUILD_HINT}")

    def _to_text(self, file_path: Path) -> str:
        """The file as Markdown for the chunker, whose chunks follow headings.

        PDFs: pymupdf4llm finds headings (by font size) and ruled tables;
        markitdown found neither (plain pdfminer text, tables as loose
        words). Its table search is most of the time (a 450-page test book:
        about 50 s, 5 s without tables), still well below embedding the
        book. Its "layout" mode is not used: it found fewer headings and runs
        its own OCR. Scans without a text layer go through our OCR."""
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            with pymupdf.open(file_path) as doc:
                try:
                    # Page by page: running headers and footers are found at the page edges
                    pages = [page["text"] for page in pymupdf_rag.to_markdown(
                        doc, show_progress=False, ignore_images=True, page_chunks=True)]
                except Exception as err:  # a PDF it cannot lay out still has text
                    logger.warning(f"Knowledge: {file_path.name}: no Markdown ({err}), indexing its plain text.")
                    pages = [page.get_text() for page in doc]
            if not "".join(pages).strip():
                return ocr_service.extract_text_from_pdf(file_path)
            return markdown_cleanup.clean_pdf(pages)
        if suffix == ".txt":
            return file_path.read_text(encoding="utf-8", errors="replace")
        if suffix == ".md":
            return markdown_cleanup.clean(file_path.read_text(encoding="utf-8", errors="replace"))
        if suffix in (".odt", ".ods", ".odp"):
            return markdown_cleanup.clean(odf_reader.to_markdown(file_path))
        # Spreadsheets: one heading per sheet, each a Markdown table (the
        # chunker repeats its header row in every piece); slides: title as
        # heading, then text and speaker notes
        text_content = self.markitdown.convert(str(file_path)).text_content or ""
        if suffix == ".pptx":
            text_content = _slide_headings(text_content)
        return markdown_cleanup.clean(text_content)

    def _ingest_file(self, file_path: Path, rel_path: str, size: int, mtime: float) -> str | None:
        """Indexes one file and records the attempt; returns the error."""
        conn = self.db.connection()
        chunk_count = 0
        try:
            started = time.monotonic()
            markdown_content = self._to_text(file_path)
            self._convert_seconds = time.monotonic() - started

            if not markdown_content or not markdown_content.strip():
                self._delete_chunks(rel_path)  # the file has no text any more
                self._record(rel_path, size, mtime, 0, "No text found in the file.")
                self.db.commit()
                return "No text found in the file."

            chunks = self.chunker.chunk_markdown(markdown_content)
            # All vectors first: if the model fails, the old chunks stay untouched
            started = time.monotonic()
            vectors = embeddings.embed([c["content"] for c in chunks], self.embedding_model, self.stats) if chunks else []
            self._embed_seconds = time.monotonic() - started
            if vectors:
                self._fit_index(len(vectors[0]))
            self._delete_chunks(rel_path)
            for chunk_idx, (chunk, vector) in enumerate(zip(chunks, vectors)):
                content = chunk["content"]
                header_path = chunk["header_path"]

                new_chunk = ChunkModel(
                    file_path=rel_path,
                    chunk_index=chunk_idx,
                    header_path=header_path,
                    content=content,
                )
                self.db.add(new_chunk)
                self.db.flush()  # assigns new_chunk.id

                conn.execute(
                    text("INSERT INTO chunks_tri (rowid, content, file_path) VALUES (:id, :content, :file_path)"),
                    {"id": new_chunk.id, "content": content, "file_path": rel_path},
                )

                # Vector index (file_path as auxiliary column for pre-filtering)
                embedding_bytes = vector_index.encode(vector)
                conn.execute(
                    text(
                        "INSERT INTO vec_chunks (chunk_id, embedding, file_path) "
                        "VALUES (:chunk_id, vec_int8(:embedding), :file_path)"
                    ),
                    {"chunk_id": new_chunk.id, "embedding": embedding_bytes, "file_path": rel_path},
                )
            chunk_count = len(chunks)
            self._record(rel_path, size, mtime, chunk_count, None, language.detect(markdown_content))
            self.db.commit()
            return None

        except Exception as e:
            self.db.rollback()
            logger.warning(f"Knowledge: could not index {rel_path}: {e}")
            # The old chunks stay (rolled back); the failure is recorded
            try:
                self._record(rel_path, size, mtime, 0, str(e) or type(e).__name__)
                self.db.commit()
            except Exception:
                self.db.rollback()
            return str(e) or type(e).__name__

    def _record(
        self, rel_path: str, size: int, mtime: float, chunks: int, error: str | None, lang: str | None = None
    ) -> None:
        record = self.db.get(KnowledgeFile, rel_path) or KnowledgeFile(file_path=rel_path)
        record.size, record.mtime, record.chunks, record.error = size, mtime, chunks, error
        record.language = lang
        record.chunking = self.chunking
        record.indexed_at = datetime.now(timezone.utc)
        self.db.add(record)

    def _delete_chunks(self, rel_path: str) -> int:
        return delete_chunks(self.db, rel_path)

    def _remove_missing(self, base_path: Path, sub_path: str | None) -> int:
        """Removes files from the index that are no longer on disk (within
        the scanned folder)."""
        prefix = sub_path.strip("/") + "/" if sub_path else ""
        known = {r.file_path for r in self.db.query(KnowledgeFile.file_path).all()}
        known |= {c.file_path for c in self.db.query(ChunkModel.file_path).distinct().all()}
        removed = 0
        for rel_path in sorted(known):
            if prefix and not rel_path.startswith(prefix):
                continue
            if (base_path / rel_path).is_file():
                continue
            forget_file(self.db, rel_path)
            removed += 1
        self.db.commit()
        return removed
