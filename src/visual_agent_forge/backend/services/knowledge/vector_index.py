"""
Visual Agent Forge - Vector Index
=================================
How chunk vectors are stored, and which embeddings model built them.

Vectors are stored as int8 (a quarter of float32), each scaled to its own
largest value, and compared by cosine distance. Embeddings come normalized
(length 1), so their values are small: about 0.02 at 2560 dimensions.
Scaling them by a fixed 127 used only about 25 of the 256 int8 levels, and
in a test with clustered vectors only 76% of the true 10 nearest chunks
were found; scaled per vector, 99%. Cosine distance does not mind that
every vector has its own scale.

Vectors of different models (or sizes, or storage formats) cannot be
compared. The index therefore records its model, vector size and format
(KnowledgeIndex); a full rebuild starts a new index for the current model,
anything else refuses to mix and says to rebuild.
"""

from __future__ import annotations

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import create_vector_table
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeIndex

# Changing how vectors are encoded or compared needs a new value here: an
# index in the old format is then rebuilt instead of mixed
VECTOR_FORMAT = "int8-scaled/cosine"

REBUILD_HINT = "Rebuild the index (all folders) once."


def encode(vector: list[float] | np.ndarray) -> bytes:
    """int8 bytes for sqlite-vec: the largest value becomes ±127."""
    values = np.asarray(vector, dtype=np.float32)
    peak = float(np.abs(values).max()) if values.size else 0.0
    if peak > 0:
        values = values * (127.0 / peak)
    return np.clip(np.round(values), -127, 127).astype(np.int8).tobytes()


def is_empty(db: Session) -> bool:
    return db.query(ChunkModel.id).first() is None


def stale(db: Session, model: str) -> str | None:
    """Why the index's vectors cannot be kept for `model` (another model
    or an older format), or None; an empty index is never stale. Checked
    before indexing, when the vector size is not known yet."""
    if is_empty(db):
        return None
    record = db.get(KnowledgeIndex, 1)
    if record is None or record.vector_format != VECTOR_FORMAT:
        return "The knowledge index was built by an older VAF version"
    if record.embedding_model != model:
        return f"The knowledge index was built with {record.embedding_model}, the embeddings model is now {model}"
    return None


def mismatch(db: Session, model: str, dim: int) -> str | None:
    """Why vectors of `model` with `dim` values do not fit the index, or None."""
    record = db.get(KnowledgeIndex, 1)
    if record is None or record.vector_format != VECTOR_FORMAT:
        return "The knowledge index was built by an older VAF version"
    if record.embedding_model != model:
        return f"The knowledge index was built with {record.embedding_model}, the embeddings model is now {model}"
    if record.dim != dim:
        return f"The embeddings model {model} returns {dim} values per vector, the index holds {record.dim}"
    return None


def reset(db: Session, model: str, dim: int) -> None:
    """A new, empty vector table for `model`; the chunks get new vectors in
    the same run (a full rebuild) or there are none yet."""
    conn = db.connection()
    conn.execute(text("DROP TABLE IF EXISTS vec_chunks"))
    create_vector_table(conn, dim)
    record = db.get(KnowledgeIndex, 1) or KnowledgeIndex(id=1)
    record.embedding_model, record.dim, record.vector_format = model, dim, VECTOR_FORMAT
    db.add(record)
    db.flush()
