"""
Visual Agent Forge - Reranking Search Hits (experimental)
=========================================================
The hybrid search ranks by vector distance and keywords; a model that
reads question and passage can judge relevance better. Ollama has no
cross-encoder endpoint, so the chat model does it: one call per search,
all candidates in one prompt, a score of 0-10 each (JSON schema enforced),
then sorted by it. Pointwise scores in one call instead of "sort these":
a small model scores reliably, it does not keep long orders straight.

A second way, also an experiment: rerank_decision asks Ollama's System One
(the model of decision steps, VAF_DECISION_MODEL) one yes/no question per
passage, "does it answer the question?", all in one call, and sorts by the
probability of yes. No text is generated and the scores are the model's
probabilities; `vaf knowledge eval --rerank --rerank-decision` compares
both on the same questions.

A third way, for a dedicated reranking model (Qwen3-Reranker and the like,
VAF_RERANKER_MODEL): rerank_yes_no asks it per passage "does it fit? yes or
no" and takes the probability of its one answer token "yes" (Ollama returns
token log-probabilities). Nothing is generated beyond that token, so a
small reranker is fast; the calls run side by side.

The Knowledge view offers all of them as a choice; the agents' knowledge_search
uses one when VAF_KNOWLEDGE_RERANK says so (default off: seconds per
search).
"""

from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

import ollama

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.knowledge.knowledge_service import query_terms
from visual_agent_forge.config import settings

CANDIDATES = 10  # default of what the hybrid search hands over (VAF_RERANK_CANDIDATES)
PARALLEL = 8  # yes/no calls at once (Ollama queues what it cannot run in parallel)
YES_NO_INSTRUCTION = "Given a question, judge whether the passage answers it (passages may be in another language)"
# Qwen3-Reranker's own prompt format (raw: Ollama's template is bypassed);
# its answer is the next token, "yes" or "no"
QWEN3_RERANKER = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct "
    "provided. Note that the answer can only be \"yes\" or \"no\".<|im_end|>\n<|im_start|>user\n"
    "<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {document}<|im_end|>\n"
    "<|im_start|>assistant\n<think>\n\n</think>\n\n"
)
PASSAGE_CHARS = 700  # per candidate: enough to judge, the prompt stays ~4k tokens
STEP_CHARS = 50  # where an excerpt of a longer passage may start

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


def excerpt(text: str, terms: list[str], size: int = PASSAGE_CHARS) -> str:
    """`size` characters of a passage: its start, or for a longer one the
    window with the most of the question's words (anywhere in a word, as
    the full-text search). A chunk can be twice as long, and the sentence that
    answers the question is often not at its start: the model must see it.
    The window with the most different words wins, then the most matches;
    a tie keeps the earliest."""
    if len(text) <= size:
        return text
    lowered = text.lower()
    found = [(m.start(), term) for term in terms
             for m in re.finditer(re.escape(term), lowered)]
    best, best_score = 0, (0, 0)
    for start in range(0, len(text) - size + STEP_CHARS, STEP_CHARS):
        inside = [term for at, term in found if start <= at < start + size - len(term)]
        score = (len(set(inside)), len(inside))
        if score > best_score:
            best, best_score = start, score
    best = min(best, len(text) - size)
    if best:  # start at a word
        space = text.find(" ", best)
        best = space + 1 if 0 <= space < best + 20 else best
    return ("… " if best else "") + text[best:best + size] + (" …" if best + size < len(text) else "")


def _passage(hit: dict[str, Any], terms: list[str]) -> tuple[str, str]:
    """(where, text) of a candidate: its file and heading, and the part of it
    with the question's words."""
    text = excerpt(" ".join((hit.get("content") or "").split()), terms)
    where = hit.get("file_path", "") + (f" › {hit['header_path']}" if hit.get("header_path") else "")
    return where, text


def _prompt(query: str, candidates: list[dict[str, Any]]) -> str:
    passages = []
    terms = query_terms(query)
    for number, hit in enumerate(candidates, start=1):
        where, text = _passage(hit, terms)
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
        # The agents' context size: another one would make Ollama reload the
        # chat model for every search (the prompt needs about 4k)
        options={"temperature": 0, "num_ctx": settings.DEFAULT_CONTEXT},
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


def rerank_decision(query: str, candidates: list[dict[str, Any]], limit: int,
                    model: str | None = None) -> list[dict[str, Any]]:
    """Like rerank, with System One: one yes/no question per candidate ("does
    this passage answer the question?") in one call, sorted by the
    probability of yes. `rerank_score` is that probability on the same 0-10
    scale (9.4 = 94 %), so the view shows both kinds alike."""
    if not candidates:
        return []
    model = model or settings.DECISION_MODEL
    terms = query_terms(query)
    questions = {}
    for number, hit in enumerate(candidates, start=1):
        where, text = _passage(hit, terms)
        questions[f"p{number}"] = {
            "type": "noul",
            "instructions": f"Does this passage answer the question? Passage from {where}:\n{text}",
            "criteria": {"true": "It answers the question, or the answer is in it",
                         "false": "It is about something else, or only mentions the words"},
        }
    started = time.monotonic()
    response = ollama.systemone(model=model, state=f"Question: {query}", questions=questions)
    answers = response.answers if hasattr(response, "answers") else response["answers"]
    logger.info(f"Knowledge: reranked {len(candidates)} hits with {model} (System One) "
                f"in {time.monotonic() - started:.1f} s.")
    ranked = []
    for rank, hit in enumerate(candidates, start=1):
        answer = answers.get(f"p{rank}")
        probability = getattr(answer, "noul", None) if answer is not None else None
        if probability is None and isinstance(answer, dict):
            probability = answer.get("noul")
        score = round(float(probability) * 10, 1) if probability is not None else None
        ranked.append({**hit, "rerank_score": score, "rank_before": rank})
    ranked.sort(key=lambda hit: (-(hit["rerank_score"] if hit["rerank_score"] is not None else -1), hit["rank_before"]))
    return ranked[:limit]



def rerank_yes_no(query: str, candidates: list[dict[str, Any]], limit: int,
                  model: str | None = None) -> list[dict[str, Any]]:
    """Like rerank, with a dedicated reranking model: per candidate the
    probability that its answer to "does the passage answer the question?"
    is yes, on the same 0-10 scale (9.4 = 94 %)."""
    if not candidates:
        return []
    model = (model or settings.RERANKER_MODEL).strip()
    if not model:
        raise ValueError("No reranking model: set VAF_RERANKER_MODEL to a reranker pulled into Ollama "
                         "(e.g. a Qwen3-Reranker GGUF).")
    terms = query_terms(query)
    raw = "reranker" in model.lower()  # its own format; any other model goes through its template

    def score(hit: dict[str, Any]) -> float | None:
        where, text = _passage(hit, terms)
        document = f"({where}) {text}"
        if raw:
            prompt = QWEN3_RERANKER.format(instruction=YES_NO_INSTRUCTION, query=query, document=document)
        else:
            prompt = (f"{YES_NO_INSTRUCTION}. Answer only yes or no.\n\nQuestion: {query}\n\n"
                      f"Passage: {document}\n\nDoes the passage answer the question?")
        response = ollama.generate(model=model, prompt=prompt, raw=raw, think=None if raw else False,
                                   logprobs=True, top_logprobs=10,
                                   options={"num_predict": 1, "temperature": 0, "num_ctx": 2048})
        return yes_probability(response), bool(_get(response, "logprobs"))

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=min(PARALLEL, len(candidates))) as pool:
        answers = list(pool.map(score, candidates))
    probabilities = [p for p, _ in answers]
    # Without a single score the search's order would stand unnoticed and
    # look like a reranker that does not help
    if all(p is None for p in probabilities):
        if not any(had for _, had in answers):
            raise ValueError(f"{model} returned no token log-probabilities (cloud models do not); "
                             "take a local model for VAF_RERANKER_MODEL.")
        raise ValueError(f"{model} answered none of the {len(candidates)} passages with yes or no; "
                         "take another model for VAF_RERANKER_MODEL.")
    logger.info(f"Knowledge: reranked {len(candidates)} hits with {model} (yes/no) "
                f"in {time.monotonic() - started:.1f} s.")
    ranked = [{**hit, "rerank_score": round(p * 10, 1) if p is not None else None, "rank_before": rank}
              for rank, (hit, p) in enumerate(zip(candidates, probabilities), start=1)]
    ranked.sort(key=lambda hit: (-(hit["rerank_score"] if hit["rerank_score"] is not None else -1), hit["rank_before"]))
    return ranked[:limit]


def _get(item: Any, key: str) -> Any:
    """A field of an Ollama response, a dict in tests, an object from the client."""
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def yes_probability(response: Any) -> float | None:
    """P(yes) of the first answer token, from its top log-probabilities:
    "Yes", " yes" and "YES" count together, as do the noes; yes / (yes + no).
    None: neither is among them (the model answered something else)."""
    tokens = _get(response, "logprobs") or []
    if not tokens:
        return None
    first = tokens[0]
    candidates = _get(first, "top_logprobs") or [first]
    yes = no = 0.0
    for item in candidates:
        word = (_get(item, "token") or "").strip().lower()
        probability = math.exp(float(_get(item, "logprob") or -1e9))
        if word == "yes":
            yes += probability
        elif word == "no":
            no += probability
    return yes / (yes + no) if yes + no > 0 else None


def by_mode(mode: str) -> Callable[..., list[dict[str, Any]]]:
    """The reranking of a mode (model, decision, reranker), looked up when
    called: tests replace the functions."""
    return {"decision": rerank_decision, "reranker": rerank_yes_no}.get(mode, rerank)
