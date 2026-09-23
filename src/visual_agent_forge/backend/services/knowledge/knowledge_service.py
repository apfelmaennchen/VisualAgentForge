from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Union

import ollama
from sqlalchemy import text
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.services.knowledge.ingestor import (
    IngestResult,
    KnowledgeIngestor,
    ProgressCallback,
)
from visual_agent_forge.config import settings

from visual_agent_forge.backend.core.database import quantize_to_int8


# Words that match almost every chunk; they only add noise to the full-text
# part (English and German, the languages the templates are written in)
_STOPWORDS = frozenset(
    """a an and are as at be by can do does for from how in is it of on or that the this to
    was what when where which who why will with you your i we our me my
    der die das den dem des ein eine einen einem einer und oder ist sind war wie was wer wo
    wann warum mit von zu zum zur im in am an auf aus bei für fur über uber nicht es sie er
    wir ich du ihr sich auch als so noch nur""".split()
)
_WORD = re.compile(r"\w+", re.UNICODE)
MAX_FTS_TERMS = 16
MIN_CANDIDATES = 20  # per side (vector / full text) before Reciprocal Rank Fusion


def build_fts_query(query: str) -> str | None:
    """FTS5 query for a natural-language question: the significant words,
    each as a quoted prefix term, combined with OR (BM25 ranks chunks that
    contain more and rarer words higher). None if nothing is left.

    The whole question as one phrase (the old behaviour) almost never
    matched, so the full-text half of the hybrid search contributed nothing.
    """
    terms: list[str] = []
    for word in _WORD.findall((query or "").lower()):
        if word in _STOPWORDS or (len(word) < 2 and not word.isdigit()) or word in terms:
            continue
        terms.append(word)
        if len(terms) == MAX_FTS_TERMS:
            break
    if not terms:
        return None
    # Words only contain \w characters, so quoting makes them plain terms
    return " OR ".join(f'"{term}"*' for term in terms)


def normalize_sub_path(sub_path: str) -> str:
    """'docs/guides', './docs/guides/', 'knowledge/docs/guides' -> 'docs/guides/'
    (chunk paths are stored relative to the knowledge folder)."""
    parts = [p for p in Path(str(sub_path).replace("\\", "/")).parts if p not in (".", "/")]
    if parts and parts[0] == settings.KNOWLEDGE_DIRNAME:
        parts = parts[1:]
    return "/".join(parts) + "/" if parts else ""


class KnowledgeService:
    def __init__(
            self,
            db_session: Session,
            embedding_model: str = settings.DEFAULT_EMBEDDINGS_MODEL,
            embedding_dim: int = settings.DEFAULT_EMBEDDINGS_DIM,
    ):
        self.db = db_session
        self.embedding_model = embedding_model
        self.embedding_dim = embedding_dim
        self._ingestor: KnowledgeIngestor | None = None

    @property
    def ingestor(self) -> KnowledgeIngestor:
        """Created on first use: it loads the chunker's tokenizer, which
        searching and reading chunks do not need (and which may have to be
        downloaded)."""
        if self._ingestor is None:
            self._ingestor = KnowledgeIngestor(self.db)
        return self._ingestor

    def _get_embedding(self, text_input: str) -> List[float]:
        response = ollama.embed(model=self.embedding_model, input=text_input)
        return response["embeddings"][0]

    def get_chunks_for_file(self, file_path: str) -> List[ChunkModel]:
        """Liest alle Chunks zu einer relativen Datei aus der Datenbank."""
        return (
            self.db.query(ChunkModel)
            .filter(ChunkModel.file_path == file_path)
            .order_by(ChunkModel.chunk_index.asc())
            .all()
        )

    def ingest_directory(
            self,
            target_dir: Union[Path, str],
            sub_path: Optional[str] = None,
            force: bool = False,
            progress: ProgressCallback | None = None,
    ) -> IngestResult:
        return self.ingestor.ingest_directory(target_dir, sub_path, force=force, progress=progress)

    def search_hybrid(
            self, query: str, sub_path: Optional[str] = None, limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Performs pre-filtered hybrid search (Vector + FTS5) using Reciprocal Rank Fusion (RRF)."""
        embedding = self._get_embedding(query)
        embedding_bytes = quantize_to_int8(embedding)

        # Sub-folder filter. vec0 metadata columns only support comparisons in
        # a KNN query (LIKE is rejected), so the prefix becomes a range
        # [prefix, prefix-with-last-char+1) that sqlite-vec applies *before*
        # picking the k nearest chunks. FTS uses an escaped LIKE.
        sub_path = normalize_sub_path(sub_path) if sub_path else None
        path_condition_vec = "AND file_path >= :path_lo AND file_path < :path_hi" if sub_path else ""
        path_condition_fts = "AND file_path LIKE :path_filter ESCAPE '\\'" if sub_path else ""

        fts_query = build_fts_query(query)
        if fts_query:
            # ORDER BY before LIMIT: keep the best matches, not arbitrary ones
            fts_select = f"""
                SELECT
                    rowid as chunk_id,
                    ROW_NUMBER() OVER (ORDER BY rank) as rank_fts
                FROM chunks_fts
                WHERE chunks_fts MATCH :query_fts
                  {path_condition_fts}
                ORDER BY rank
                LIMIT :k_search"""
        else:
            fts_select = "SELECT NULL AS chunk_id, NULL AS rank_fts WHERE 0"

        sql = text(f"""
            WITH vec_matches AS (
                SELECT 
                    chunk_id,
                    distance,
                    ROW_NUMBER() OVER (ORDER BY distance ASC) as rank_vec
                FROM vec_chunks
                WHERE embedding MATCH vec_int8(:embedding) 
                  AND k = :k_search
                  {path_condition_vec}
            ),
            fts_matches AS (
                {fts_select}
            )
            SELECT 
                c.id as chunk_id,
                c.file_path,
                c.chunk_index,
                c.header_path,
                c.content,
                COALESCE(v.distance, 1.0) as distance,
                v.rank_vec,
                f.rank_fts,
                (COALESCE(1.0 / (60 + v.rank_vec), 0.0) + COALESCE(1.0 / (60 + f.rank_fts), 0.0)) as rrf_score
            FROM chunks c
            LEFT JOIN vec_matches v ON c.id = v.chunk_id
            LEFT JOIN fts_matches f ON c.id = f.chunk_id
            WHERE (v.chunk_id IS NOT NULL OR f.chunk_id IS NOT NULL)
            ORDER BY rrf_score DESC
            LIMIT :limit
        """)

        k_search = max(limit * 4, MIN_CANDIDATES)

        params = {
            "embedding": embedding_bytes,
            "k_search": k_search,
            "limit": limit,
        }
        if fts_query:
            params["query_fts"] = fts_query
        if sub_path:
            prefix = normalize_sub_path(sub_path)
            # '_' and '%' in folder names are literal characters, not wildcards
            escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params["path_filter"] = f"{escaped}%"
            params["path_lo"] = prefix
            params["path_hi"] = prefix[:-1] + chr(ord(prefix[-1]) + 1)

        results = self.db.connection().execute(sql, params).mappings().all()
        return [dict(row) for row in results]

    def fetch_chunk_with_neighbors(self, chunk_id: int) -> Optional[Dict[str, Any]]:
        """Holt einen spezifischen Chunk sowie Metadaten der direkten Nachbarn."""
        chunk_sql = text("""
            SELECT id, file_path, chunk_index, header_path, content 
            FROM chunks 
            WHERE id = :chunk_id
        """)
        conn = self.db.connection()
        row = conn.execute(chunk_sql, {"chunk_id": chunk_id}).mappings().first()

        if not row:
            return None

        file_path = row["file_path"]
        chunk_index = row["chunk_index"]

        neighbors_sql = text("""
            SELECT id, header_path, chunk_index 
            FROM chunks 
            WHERE file_path = :file_path 
              AND chunk_index IN (:prev_idx, :next_idx)
        """)
        neighbors = (
            conn.execute(
                neighbors_sql,
                {
                    "file_path": file_path,
                    "prev_idx": chunk_index - 1,
                    "next_idx": chunk_index + 1,
                },
            )
            .mappings()
            .all()
        )

        prev_row = next((n for n in neighbors if n["chunk_index"] == chunk_index - 1), None)
        next_row = next((n for n in neighbors if n["chunk_index"] == chunk_index + 1), None)

        return {
            "chunk": dict(row),
            "prev": dict(prev_row) if prev_row else None,
            "next": dict(next_row) if next_row else None,
        }

    def fetch_context_window(
            self, chunk_id: int, before: int = 1, after: int = 1
    ) -> Optional[Dict[str, Any]]:
        """Holt einen zusammenhängenden Bereich von Chunks um einen Anker-Chunk herum."""
        anchor_sql = text("SELECT file_path, chunk_index FROM chunks WHERE id = :chunk_id")
        conn = self.db.connection()
        anchor = conn.execute(anchor_sql, {"chunk_id": chunk_id}).mappings().first()

        if not anchor:
            return None

        file_path = anchor["file_path"]
        center_idx = anchor["chunk_index"]

        window_sql = text("""
            SELECT id, chunk_index, header_path, content 
            FROM chunks 
            WHERE file_path = :file_path 
              AND chunk_index BETWEEN :min_idx AND :max_idx
            ORDER BY chunk_index ASC
        """)

        rows = (
            conn.execute(
                window_sql,
                {
                    "file_path": file_path,
                    "min_idx": center_idx - before,
                    "max_idx": center_idx + after,
                },
            )
            .mappings()
            .all()
        )

        return {
            "file_path": file_path,
            "center_index": center_idx,
            "chunks": [dict(r) for r in rows],
        }