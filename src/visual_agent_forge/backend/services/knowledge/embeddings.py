"""
Visual Agent Forge - Embeddings
===============================
Vectors for knowledge chunks and search queries from the configured Ollama
embeddings model. One request per batch instead of per chunk: indexing a
long document made hundreds of round trips before.
"""

from __future__ import annotations

import ollama

from visual_agent_forge.config import settings

BATCH_SIZE = 32


def embed(texts: list[str], model: str | None = None) -> list[list[float]]:
    """One vector per text, in order."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        response = ollama.embed(model=model or settings.DEFAULT_EMBEDDINGS_MODEL, input=batch)
        vectors.extend(response["embeddings"])
    if len(vectors) != len(texts):
        raise RuntimeError(f"The embeddings model returned {len(vectors)} vectors for {len(texts)} texts.")
    return vectors


def embed_one(text: str, model: str | None = None) -> list[float]:
    return embed([text], model)[0]
