"""
Visual Agent Forge - Embeddings
===============================
Vectors for knowledge chunks and search queries from the configured Ollama
embeddings model. One request per batch instead of per chunk: indexing a
long document made hundreds of round trips before.

Ollama reports the tokens each request used (`prompt_eval_count`).
EmbedStats sums them per indexing run, which shows how well the chunker's
size estimate fits the model, without a tokenizer of our own.
"""

from __future__ import annotations

from dataclasses import dataclass

import ollama

from visual_agent_forge.config import settings

BATCH_SIZE = 32

# Embeddings models trained to see search queries with an instruction in
# front (documents without one): a bare question lands farther from the
# passages that answer it. By model name prefix; only models whose
# documents need no prefix of their own are listed (that would need a
# rebuild). Qwen3-Embedding: "Instruct: <task>\nQuery: <query>".
QUERY_INSTRUCTIONS = {
    "qwen3-embedding": "Instruct: Given a question, retrieve passages of the documents that answer it\nQuery: ",
    "mxbai-embed-large": "Represent this sentence for searching relevant passages: ",
    "snowflake-arctic-embed": "Represent this sentence for searching relevant passages: ",
}


@dataclass
class EmbedStats:
    chunks: int = 0
    characters: int = 0
    tokens: int = 0  # as counted by the embeddings model
    # The batches that reported a count (older Ollama versions report none)
    counted_chunks: int = 0
    counted_characters: int = 0

    def add(self, texts: list[str], tokens: int | None) -> None:
        self.chunks += len(texts)
        self.characters += sum(len(t) for t in texts)
        if tokens:
            self.tokens += tokens
            self.counted_chunks += len(texts)
            self.counted_characters += sum(len(t) for t in texts)

    def summary(self) -> str:
        text = f"embedded {self.chunks} chunks, Ø {self.characters / max(self.chunks, 1):.0f} characters"
        if self.counted_chunks:
            text += (f", Ø {self.tokens / self.counted_chunks:.0f} tokens per chunk"
                     f" ({self.counted_characters / self.tokens:.1f} characters per token)")
        return text


def embed(texts: list[str], model: str | None = None, stats: EmbedStats | None = None) -> list[list[float]]:
    """One vector per text, in order."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        response = ollama.embed(model=model or settings.DEFAULT_EMBEDDINGS_MODEL, input=batch)
        vectors.extend(response["embeddings"])
        if stats is not None:
            stats.add(batch, getattr(response, "prompt_eval_count", None))
    if len(vectors) != len(texts):
        raise RuntimeError(f"The embeddings model returned {len(vectors)} vectors for {len(texts)} texts.")
    return vectors


def embed_one(text: str, model: str | None = None) -> list[float]:
    return embed([text], model)[0]


def query_text(query: str, model: str | None = None) -> str:
    """The query as the embeddings model expects it (see QUERY_INSTRUCTIONS)."""
    name = (model or settings.DEFAULT_EMBEDDINGS_MODEL).lower().split("/")[-1]
    for prefix, instruction in QUERY_INSTRUCTIONS.items():
        if name.startswith(prefix):
            return instruction + query
    return query


def embed_query(query: str, model: str | None = None) -> list[float]:
    """The vector of a search query (with the model's query instruction)."""
    return embed_one(query_text(query, model), model)
