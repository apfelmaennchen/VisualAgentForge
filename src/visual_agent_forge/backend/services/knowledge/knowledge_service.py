"""
Visual Agent Forge - Knowledge Search
=====================================
Reading the knowledge index: hybrid search (vectors + full text, merged
with Reciprocal Rank Fusion), a file's chunks, a chunk with its
neighbours. Module functions that get the DB session (indexing is in
ingestor.py).
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.services.knowledge import embeddings, vector_index
from visual_agent_forge.config import settings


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
    # PurePosixPath: on Windows, Path('/docs') has the root '\\' as a part
    parts = [p for p in PurePosixPath(str(sub_path).replace("\\", "/")).parts if p not in (".", "/")]
    if parts and parts[0] == settings.KNOWLEDGE_DIRNAME:
        parts = parts[1:]
    return "/".join(parts) + "/" if parts else ""


def get_chunks_for_file(db: Session, file_path: str) -> List[ChunkModel]:
    """The chunks of a file (path relative to knowledge/), in order."""
    return (
        db.query(ChunkModel)
        .filter(ChunkModel.file_path == file_path)
        .order_by(ChunkModel.chunk_index.asc())
        .all()
    )


def search_hybrid(db: Session, query: str, sub_path: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
    """Performs pre-filtered hybrid search (Vector + FTS5) using Reciprocal Rank Fusion (RRF)."""
    if vector_index.is_empty(db):
        return []
    embedding = embeddings.embed_one(query)
    problem = vector_index.mismatch(db, settings.DEFAULT_EMBEDDINGS_MODEL, len(embedding))
    if problem:
        raise ValueError(f"{problem}. {vector_index.REBUILD_HINT}")
    embedding_bytes = vector_index.encode(embedding)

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

    results = db.connection().execute(sql, params).mappings().all()
    return [dict(row) for row in results]


def fetch_chunk_with_neighbors(db: Session, chunk_id: int) -> Optional[Dict[str, Any]]:
    """A chunk with the ids and headings of its neighbours in the file."""
    chunk_sql = text("""
        SELECT id, file_path, chunk_index, header_path, content 
        FROM chunks 
        WHERE id = :chunk_id
    """)
    conn = db.connection()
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


def fetch_context_window(db: Session, chunk_id: int, before: int = 1, after: int = 1) -> Optional[Dict[str, Any]]:
    """The chunks around an anchor chunk (`before` and `after` of it), in order."""
    anchor_sql = text("SELECT file_path, chunk_index FROM chunks WHERE id = :chunk_id")
    conn = db.connection()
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


def get_file_outline(db: Session, file_path: str) -> List[Dict[str, Any]]:
    """The chunks of a file in order with their heading path (for the outline)."""
    sql = text("""
        SELECT 
            id,
            chunk_index,
            header_path
        FROM chunks
        WHERE file_path = :file_path
        ORDER BY chunk_index ASC
    """)
    rows = db.connection().execute(sql, {"file_path": file_path}).mappings().all()
    return [dict(row) for row in rows]
