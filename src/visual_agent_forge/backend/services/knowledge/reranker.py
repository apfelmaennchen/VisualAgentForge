"""
Visual Agent Forge - Reranking Search Hits (experimental)
=========================================================
The hybrid search ranks by vector distance and keywords; a model that
reads question and passage can judge relevance better. Ollama has no
cross-encoder endpoint, so the chat model does it: one call per search,
all candidates in one prompt, a score of 0-10 each (JSON schema enforced),
then sorted by it. Pointwise scores in one call instead of "sort these":
a small model scores reliably, it does not keep long orders straight.

For now only the search in the Knowledge view uses it (a switch), to see
on real documents whether it is worth the seconds it costs.
"""

from __future__ import annotations

import json
import time
from typing import Any

import ollama

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.config import settings

CANDIDATES = 20  # what the hybrid search hands over
PASSAGE_CHARS = 700  # per candidate: enough to judge, the prompt stays ~4k tokens
NUM_CTX = 8192

SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "score": {"type": "integer", "minimum": 0, "maximum": 10}},
                "required": ["id", "score"],
            },
        }
    },
    "required": ["scores"],
}

INSTRUCTIONS = (
    "You judge search results. For each passage, rate how well it answers the question: "
    "10 = answers it directly, 5 = related but does not answer it, 0 = unrelated or boilerplate "
    "(links, page headers, lists of sources). Passages may be in another language than the question. "
    "Return a score for every passage id."
)


def _prompt(query: str, candidates: list[dict[str, Any]]) -> str:
    passages = []
    for number, hit in enumerate(candidates, start=1):
        text = " ".join((hit.get("content") or "").split())[:PASSAGE_CHARS]
        where = hit.get("file_path", "") + (f" › {hit['header_path']}" if hit.get("header_path") else "")
        passages.append(f"[{number}] ({where})\n{text}")
    return f"Question: {query}\n\nPassages:\n\n" + "\n\n".join(passages)


def rerank(query: str, candidates: list[dict[str, Any]], limit: int, model: str | None = None) -> list[dict[str, Any]]:
    """The candidates sorted by the model's score, the best `limit`. Each
    hit gets `rerank_score` (None: the model skipped it) and `rank_before`
    (its place in the hybrid search). A tie keeps the search's order."""
    if not candidates:
        return []
    model = model or settings.rerank_model
    started = time.monotonic()
    response = ollama.chat(
        model=model,
        messages=[{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": _prompt(query, candidates)}],
        format=SCHEMA,
        options={"temperature": 0, "num_ctx": NUM_CTX},
        think=False,
    )
    scores = parse_scores(response["message"]["content"], len(candidates))
    logger.info(f"Knowledge: reranked {len(candidates)} hits with {model} in {time.monotonic() - started:.1f} s.")
    ranked = []
    for rank, hit in enumerate(candidates, start=1):
        ranked.append({**hit, "rerank_score": scores.get(rank), "rank_before": rank})
    ranked.sort(key=lambda hit: (-(hit["rerank_score"] if hit["rerank_score"] is not None else -1), hit["rank_before"]))
    return ranked[:limit]


def parse_scores(content: str, count: int) -> dict[int, float]:
    """{passage number: score}; numbers outside 1..count and unreadable
    answers are ignored (then the search's order stands)."""
    try:
        items = json.loads(content).get("scores") or []
    except (json.JSONDecodeError, AttributeError):
        logger.warning("Knowledge: the reranking model gave no readable scores; keeping the search order.")
        return {}
    scores: dict[int, float] = {}
    for item in items:
        try:
            number, score = int(item["id"]), float(item["score"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= number <= count and number not in scores:
            scores[number] = max(0.0, min(10.0, score))
    return scores
