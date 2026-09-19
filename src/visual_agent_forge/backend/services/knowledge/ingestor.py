from pathlib import Path

import ollama
from markitdown import MarkItDown
from sqlalchemy import text
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import quantize_to_int8
from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.services.knowledge.markdown_chunker import (
    MarkdownChunker,
)
from visual_agent_forge.backend.services.ocr_service import ocr_service
from visual_agent_forge.config import settings


class KnowledgeIngestor:
    def __init__(
        self,
        db_session: Session,
        embedding_model: str = settings.DEFAULT_EMBEDDINGS_MODEL,
        tokenizer_model: str = settings.DEFAULT_EMBEDDINGS_TOKENIZER,
        target_tokens: int = settings.DEFAULT_CHUNK_TOKENS,
        hard_max_tokens: int = settings.DEFAULT_CHUNK_MAX_TOKENS,
    ):
        self.db = db_session
        self.embedding_model = embedding_model
        self.markitdown = MarkItDown()
        self.chunker = MarkdownChunker(
            model_name=tokenizer_model,
            target_tokens=target_tokens,
            hard_max_tokens=hard_max_tokens,
        )

    def _get_embedding(self, text_input: str) -> list[float]:
        response = ollama.embed(model=self.embedding_model, input=text_input)
        return response["embeddings"][0]

    def ingest_directory(
        self, target_dir: Path | str, sub_path: str | None = None
    ) -> int:
        base_path = Path(target_dir)
        scan_path = base_path / sub_path if sub_path else base_path

        if not scan_path.exists():
            raise FileNotFoundError(f"Path '{scan_path}' does not exist.")

        processed_files = 0
        patterns = ["*.md", "*.txt", "*.pdf", "*.docx"]
        files = []
        for pattern in patterns:
            files.extend(scan_path.rglob(pattern))

        conn = self.db.connection()

        for file_path in files:
            # Relevanter Pfad bezogen auf base_path (behält den sub_path Prefix)
            rel_path = file_path.relative_to(base_path).as_posix()

            try:
                result = self.markitdown.convert(str(file_path))
                markdown_content = result.text_content

                # OCR Fallback für gescannte PDFs ohne Text-Layer
                if (
                    file_path.suffix.lower() == ".pdf"
                    and (not markdown_content or not markdown_content.strip())
                ):
                    markdown_content = ocr_service.extract_text_from_pdf(file_path)

                if not markdown_content or not markdown_content.strip():
                    continue

                chunks = self.chunker.chunk_markdown(markdown_content)

                # Idempotenz: Alte Einträge über SQLAlchemy löschen
                existing_chunks = (
                    self.db.query(ChunkModel.id)
                    .filter(ChunkModel.file_path == rel_path)
                    .all()
                )

                if existing_chunks:
                    ids_to_delete = [c.id for c in existing_chunks]

                    # 1. ORM Cleanup
                    self.db.query(ChunkModel).filter(
                        ChunkModel.id.in_(ids_to_delete)
                    ).delete(synchronize_session=False)

                    # 2. Virtual Tables Cleanup
                    delete_params = [{"id": cid} for cid in ids_to_delete]
                    conn.execute(
                        text("DELETE FROM vec_chunks WHERE chunk_id = :id"),
                        delete_params,
                    )
                    conn.execute(
                        text("DELETE FROM chunks_fts WHERE rowid = :id"),
                        delete_params,
                    )

                # Chunks einfügen
                for chunk_idx, chunk in enumerate(chunks):
                    content = chunk["content"]
                    header_path = chunk["header_path"]

                    # 1. ORM Model Chunk
                    new_chunk = ChunkModel(
                        file_path=rel_path,
                        chunk_index=chunk_idx,
                        header_path=header_path,
                        content=content,
                    )
                    self.db.add(new_chunk)
                    self.db.flush()  # Erzeugt new_chunk.id

                    # 2. Full-Text-Search Index
                    conn.execute(
                        text(
                            "INSERT INTO chunks_fts (rowid, content, file_path, header_path) "
                            "VALUES (:id, :content, :file_path, :header_path)"
                        ),
                        {
                            "id": new_chunk.id,
                            "content": content,
                            "file_path": rel_path,
                            "header_path": header_path,
                        },
                    )

                    # 3. Vector Index (Inkl. file_path Auxiliary Column für Pre-Filtering)
                    embedding = self._get_embedding(content)
                    embedding_bytes = quantize_to_int8(embedding)

                    conn.execute(
                        text(
                            "INSERT INTO vec_chunks (chunk_id, embedding, file_path) "
                            "VALUES (:chunk_id, vec_int8(:embedding), :file_path)"
                        ),
                        {
                            "chunk_id": new_chunk.id,
                            "embedding": embedding_bytes,
                            "file_path": rel_path,
                        },
                    )

                self.db.commit()
                processed_files += 1

            except Exception as e:
                self.db.rollback()
                print(f"Error processing file {rel_path}: {e}")

        return processed_files