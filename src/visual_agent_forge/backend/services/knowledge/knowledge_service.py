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

from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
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
# Full-text hits below this share of the best hit's BM25 score are dropped.
# Fusion only sees ranks: without the cut, a chunk that merely contains
# "wurden" and "Erde" (BM25 ~0) still gets a rank, and with a vector rank
# on top it beats the one chunk that contains the rare word asked for.
FTS_MIN_SHARE = 0.2


def query_terms(query: str) -> list[str]:
    """The significant words of a question, lower case, in order."""
    terms: list[str] = []
    for word in _WORD.findall((query or "").lower()):
        if word in _STOPWORDS or (len(word) < 2 and not word.isdigit()) or word in terms:
            continue
        terms.append(word)
        if len(terms) == MAX_FTS_TERMS:
            break
    return terms


MIN_TERM = 3  # trigrams: shorter words ("kg", "11") cannot be searched


def build_fts_query(query: str) -> str | None:
    """Full-text query for a natural-language question: its significant
    words of three or more letters, combined with OR (BM25 ranks chunks
    that contain more and rarer words higher). The table holds substrings
    (trigrams), so a word matches anywhere in a word: "Proben" finds
    "Bodenproben", "Gestein" "Mondgestein", "probe" "Proben". None if
    nothing is left.

    The whole question as one phrase (the first version) almost never
    matched. A word table (whole words and word beginnings) came before
    the substrings: it missed compounds, and its prefixes ("apollo*")
    matched every chunk of a document and crowded out the answer."""
    terms = [t for t in query_terms(query) if len(t) >= MIN_TERM]
    # Words only contain \w characters, so quoting makes them plain terms
    return " OR ".join(f'"{term}"' for term in terms) or None


def normalize_sub_path(sub_path: str) -> str:
    """'docs/guides', './docs/guides/', 'knowledge/docs/guides' -> 'docs/guides/'
    (chunk paths are stored relative to the knowledge folder)."""
    # PurePosixPath: on Windows, Path('/docs') has the root '\\' as a part
    parts = [p for p in PurePosixPath(str(sub_path).replace("\\", "/")).parts if p not in (".", "/")]
    if parts and parts[0] == settings.KNOWLEDGE_DIRNAME:
        parts = parts[1:]
    return "/".join(parts) + "/" if parts else ""


def search_scope(db: Session, sub_path: str) -> tuple[str, bool]:
    """(path, is_file): a sub_path that names an indexed file limits a
    search to that file (the dossier check looks a quote up in the file it
    is cited for: among the whole folder's hits the right chunk was often
    missing); anything else is a folder."""
    folder = normalize_sub_path(sub_path)
    file = folder.rstrip("/")
    if file and db.query(ChunkModel.id).filter(ChunkModel.file_path == file).first() is not None:
        return file, True
    return folder, False


def get_chunks_for_file(db: Session, file_path: str) -> List[ChunkModel]:
    """The chunks of a file (path relative to knowledge/), in order."""
    return (
        db.query(ChunkModel)
        .filter(ChunkModel.file_path == file_path)
        .order_by(ChunkModel.chunk_index.asc())
        .all()
    )


def search_hybrid(
    db: Session, query: str, sub_path: Optional[str] = None, limit: int = 5,
    candidates: Optional[int] = None, embedding: Optional[List[float]] = None,
    keyword_weight: Optional[float] = None, rrf_k: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Performs pre-filtered hybrid search (Vector + FTS5) using Reciprocal Rank Fusion (RRF).
    The keyword side counts `keyword_weight` (VAF_KNOWLEDGE_KEYWORD_WEIGHT),
    the meaning side 1, a place 1/(rrf_k + place) (VAF_KNOWLEDGE_RRF_K;
    see fused_score).

    `candidates`: how many hits each side brings into the fusion (default:
    4 x limit, at least MIN_CANDIDATES); `embedding`: the query's vector if
    it was made already (the evaluation searches one question several ways)."""
    if vector_index.is_empty(db):
        return []
    embedding = embedding if embedding is not None else embeddings.embed_query(query)
    problem = vector_index.mismatch(db, settings.DEFAULT_EMBEDDINGS_MODEL, len(embedding))
    if problem:
        raise ValueError(f"{problem}. {vector_index.REBUILD_HINT}")
    embedding_bytes = vector_index.encode(embedding)

    # Sub-folder filter. vec0 metadata columns only support comparisons in
    # a KNN query (LIKE is rejected), so the prefix becomes a range
    # [prefix, prefix-with-last-char+1) that sqlite-vec applies *before*
    # picking the k nearest chunks. FTS uses an escaped LIKE.
    scope = search_scope(db, sub_path) if sub_path else None
    if scope and not scope[0]:  # '.' or 'knowledge': the whole knowledge base
        scope = None
    path_condition_vec = "AND file_path >= :path_lo AND file_path < :path_hi" if scope else ""
    path_condition_fts = "AND file_path LIKE :path_filter ESCAPE '\\'" if scope else ""

    fts_query = build_fts_query(query)
    if fts_query:
        # ORDER BY before LIMIT: keep the best matches, not arbitrary ones.
        # FTS5's rank is BM25 negated (lower is better): keep what scores at
        # least FTS_MIN_SHARE of the best (see there).
        fts_select = """
            SELECT chunk_id, ROW_NUMBER() OVER (ORDER BY score) as rank_fts
            FROM fts_raw
            WHERE score <= (SELECT MIN(score) FROM fts_raw) * :fts_min_share"""
        fts_raw = f"""
        fts_raw AS (
            SELECT rowid as chunk_id, rank as score
            FROM chunks_tri
            WHERE chunks_tri MATCH :query_fts
              {path_condition_fts}
            ORDER BY rank
            LIMIT :k_search
        ),"""
    else:
        fts_select = "SELECT NULL AS chunk_id, NULL AS rank_fts WHERE 0"
        fts_raw = ""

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
        ),{fts_raw}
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
            (COALESCE(1.0 / (:rrf_k + v.rank_vec), 0.0)
             + :w_fts * COALESCE(1.0 / (:rrf_k + f.rank_fts), 0.0)) as rrf_score
        FROM chunks c
        LEFT JOIN vec_matches v ON c.id = v.chunk_id
        LEFT JOIN fts_matches f ON c.id = f.chunk_id
        WHERE (v.chunk_id IS NOT NULL OR f.chunk_id IS NOT NULL)
        ORDER BY rrf_score DESC
        LIMIT :limit
    """)

    k_search = candidates or max(limit * 4, MIN_CANDIDATES)

    params = {
        "embedding": embedding_bytes,
        "k_search": k_search,
        "limit": limit,
        "w_fts": settings.KNOWLEDGE_KEYWORD_WEIGHT if keyword_weight is None else keyword_weight,
        "rrf_k": settings.KNOWLEDGE_RRF_K if rrf_k is None else rrf_k,
    }
    if fts_query:
        params["query_fts"] = fts_query
        params["fts_min_share"] = FTS_MIN_SHARE
    if scope:
        prefix, is_file = scope
        # '_' and '%' in folder names are literal characters, not wildcards
        escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["path_filter"] = escaped if is_file else f"{escaped}%"
        params["path_lo"] = prefix
        # A file: only its own path (the range holds nothing else)
        params["path_hi"] = prefix + "\x01" if is_file else prefix[:-1] + chr(ord(prefix[-1]) + 1)

    results = db.connection().execute(sql, params).mappings().all()
    return [dict(row) for row in results]


RRF_K = 60  # fusing several phrasings of one question (search_queries)


def fused_score(rank_vec: Optional[int], rank_fts: Optional[int], keyword_weight: float, k: int) -> float:
    """search_hybrid's fusion in Python, to reorder its rows with another
    keyword weight (the eval compares weights on one search per question).
    The meaning side counts 1; the defaults (k 5, keywords 0.5) are measured
    in config.py."""
    return ((1.0 / (k + rank_vec) if rank_vec else 0.0)
            + keyword_weight * (1.0 / (k + rank_fts) if rank_fts else 0.0))


def search_queries(
    db: Session, queries: List[str], sub_path: Optional[str] = None, limit: int = 5
) -> List[Dict[str, Any]]:
    """Several phrasings of one question (e.g. in each language of the
    documents), each searched, fused by rank (RRF): a chunk found by more
    phrasings, or found high, comes first. One query: search_hybrid."""
    queries = [q for q in dict.fromkeys(q.strip() for q in queries) if q]
    if len(queries) <= 1:
        return search_hybrid(db, queries[0] if queries else "", sub_path, limit)
    fused: Dict[int, Dict[str, Any]] = {}
    for query in queries:
        for rank, row in enumerate(search_hybrid(db, query, sub_path, max(limit * 3, 15)), start=1):
            hit = fused.setdefault(row["chunk_id"], {**row, "rrf_score": 0.0})
            hit["rrf_score"] += 1.0 / (RRF_K + rank)
            if row["distance"] is not None and (hit["distance"] is None or row["distance"] < hit["distance"]):
                hit["distance"] = row["distance"]
    return sorted(fused.values(), key=lambda hit: -hit["rrf_score"])[:limit]


def file_languages(db: Session, paths: Optional[List[str]] = None) -> Dict[str, str]:
    """Language of indexed files (all, or these), as far as it was found."""
    query = db.query(KnowledgeFile.file_path, KnowledgeFile.language).filter(KnowledgeFile.language.isnot(None))
    if paths is not None:
        query = query.filter(KnowledgeFile.file_path.in_(paths))
    return dict(query.all())


def language_counts(db: Session) -> Dict[str, int]:
    """Files per language in the index."""
    counts: Dict[str, int] = {}
    for language in file_languages(db).values():
        counts[language] = counts.get(language, 0) + 1
    return counts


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


def outline_sections(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Consecutive chunks under the same heading path as sections, with the
    ids of their chunks. Formatting marks (**bold**) are left out of the
    headings."""
    sections: List[Dict[str, Any]] = []
    for row in rows:
        header = re.sub(r"[*_`]+", "", row["header_path"] or "").strip() or "(General / Uncategorized)"
        if sections and sections[-1]["header"] == header:
            sections[-1]["ids"].append(row["id"])
        else:
            sections.append({"header": header, "ids": [row["id"]]})
    return sections


def reading_windows(sections: List[Dict[str, Any]], max_chunks: int) -> List[Dict[str, Any]]:
    """The sections in reading portions of at most `max_chunks` chunks: small
    neighbours share a window, a long section is split into parts. Split by
    position, not by id arithmetic: chunk ids are numbered across all files
    and need not be consecutive within one."""
    windows: List[Dict[str, Any]] = []
    headers: List[str] = []
    ids: List[int] = []

    def close() -> None:
        nonlocal headers, ids
        if ids:
            windows.append(_window(_group_title(headers), headers, ids))
        headers, ids = [], []

    for section in sections:
        count = len(section["ids"])
        if count > max_chunks:
            close()
            parts = [section["ids"][i:i + max_chunks] for i in range(0, count, max_chunks)]
            for number, part in enumerate(parts, 1):
                windows.append(_window(f"{section['header']} (part {number}/{len(parts)})", [section["header"]], part))
            continue
        if len(ids) + count > max_chunks:
            close()
        headers.append(section["header"])
        ids.extend(section["ids"])
    close()
    return windows


def _window(title: str, headers: List[str], ids: List[int]) -> Dict[str, Any]:
    return {"title": title, "headers": list(headers), "first_chunk": ids[0], "last_chunk": ids[-1],
            "chunk_count": len(ids)}


def _group_title(headers: List[str]) -> str:
    if len(headers) <= 2:
        return " & ".join(headers)
    return f"{headers[0]} … {headers[-1]} ({len(headers)} sections)"


def fetch_chunk_range(db: Session, first_chunk: int, last_chunk: int) -> Dict[str, Any]:
    """The chunks from `first_chunk` to `last_chunk` (ids, both included) of
    one file, in order. Raises ValueError for unknown ids, ids of different
    files or a range the wrong way round."""
    conn = db.connection()
    anchors = {
        r["id"]: r for r in conn.execute(
            text("SELECT id, file_path, chunk_index FROM chunks WHERE id IN (:a, :b)"),
            {"a": first_chunk, "b": last_chunk},
        ).mappings().all()
    }
    for chunk_id in (first_chunk, last_chunk):
        if chunk_id not in anchors:
            raise ValueError(f"No chunk with ID {chunk_id}. knowledge_file_outline lists a file's chunks.")
    first, last = anchors[first_chunk], anchors[last_chunk]
    if first["file_path"] != last["file_path"]:
        raise ValueError(f"Chunks {first_chunk} and {last_chunk} belong to different files.")
    if first["chunk_index"] > last["chunk_index"]:
        raise ValueError(f"Chunk {first_chunk} comes after {last_chunk}: give the first one first.")
    rows = conn.execute(
        text("""
            SELECT id, chunk_index, header_path, content FROM chunks
            WHERE file_path = :file_path AND chunk_index BETWEEN :lo AND :hi
            ORDER BY chunk_index ASC
        """),
        {"file_path": first["file_path"], "lo": first["chunk_index"], "hi": last["chunk_index"]},
    ).mappings().all()
    return {"file_path": first["file_path"], "chunks": [dict(r) for r in rows]}
