"""
Visual Agent Forge - Knowledge Search Evaluation
================================================
Measures the knowledge search with questions whose answer is known (the
project's knowledge_eval.yaml), so a change of chunk size, embeddings
model, search or reranking is judged on numbers instead of one question
tried by hand.

Per question:

- search: the place of the right chunk in the hybrid search as the
  Knowledge view and the agents' knowledge_search run it (20 candidates per
  side), with the question's alternatives if it has some;
- meaning / keywords: its place on each side alone (does the vector find
  it, does the full text?);
- rerank (optional, a model call per question): its place after reranking;
- in index: whether the expected passage is in any chunk at all (if not,
  the document was converted or chunked badly, not searched badly).

The right chunk is the one that contains `expect` (case, spaces and line
breaks do not matter), in `file` if given. Each run is saved in
.forge/evals/ with the settings it ran with, and compared with the run
before.

Call from worker threads: embeddings and reranking are blocking.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

import yaml
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile, KnowledgeIndex
from visual_agent_forge.backend.schemas.knowledge_eval import EvalFile, EvalQuestion
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import embeddings, knowledge_service, reranker, vector_index
from visual_agent_forge.config import settings

SEARCH_DEPTH = 20  # places of the hybrid search looked at (the view shows up to 20)
SIDE_DEPTH = 200  # places per side looked at for meaning / keywords
TOP = 5  # "found": among the first TOP hits, what an agent usually reads

EXAMPLE = """\
# Questions with a known answer, to measure the knowledge search:
#   vaf knowledge eval            (add --rerank to measure reranking too)
#
# question:     asked as a person would ask it
# expect:       a few words of the answer as they are in the document; the
#               chunk containing them is the right hit (case and line breaks
#               do not matter). Keep it short: a rebuild with another chunk
#               size must not cut it in two.
# file:         optional: the document (its name or its path in knowledge/)
# alternatives: optional: other phrasings, as an agent would add them
#
# 20-30 real questions over several documents tell more than many easy ones;
# the hard ones (other words than the text uses) are the interesting ones.
questions:
  - question: Wie viele Kilo Proben brachte Apollo 11 mit?
    expect: 21,6 kg Gestein
    file: Apollo 11 - Wikipedia.pdf
    note: other words than the text (Kilo/kg, Proben/Bodenproben)
"""


class EvalFileError(ValueError):
    """The question file is missing or invalid; the message says why."""


@dataclass
class QuestionResult:
    question: str
    expect: str
    file: str | None
    in_index: bool  # the expected passage is in some chunk
    search: int | None = None  # place in the hybrid search (None: not within SEARCH_DEPTH)
    meaning: int | None = None
    keywords: int | None = None
    rerank: int | None = None
    found_in: str | None = None  # the right chunk's file and heading
    error: str | None = None


@dataclass
class Summary:
    questions: int
    top1: int
    top5: int
    mrr: float  # mean of 1/place (0 when not found): 1.0 = always first
    missing: int  # rank is None


@dataclass
class EvalRun:
    started_at: str
    setup: dict[str, Any]
    results: list[QuestionResult] = field(default_factory=list)
    summaries: dict[str, Summary] = field(default_factory=dict)
    path: str | None = None

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("path", None)
        return data


def eval_file(project: ProjectContext) -> Path:
    return Path(project.path) / settings.KNOWLEDGE_EVAL_FILE


def runs_dir(project: ProjectContext) -> Path:
    return Path(project.path) / settings.FORGE_DIRNAME / settings.EVALS_DIRNAME / "knowledge"


def write_example(project: ProjectContext) -> Path:
    """Creates knowledge_eval.yaml with an example; an existing file stays."""
    path = eval_file(project)
    if path.exists():
        raise EvalFileError(f"{path.name} exists already; edit it instead.")
    path.write_text(EXAMPLE, encoding="utf-8")
    return path


def load_questions(project: ProjectContext) -> list[EvalQuestion]:
    path = eval_file(project)
    if not path.is_file():
        raise EvalFileError(f"No {path.name} in the project; `vaf knowledge eval --init` creates one with an example.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        questions = EvalFile.model_validate(data).questions
    except yaml.YAMLError as err:
        raise EvalFileError(f"{path.name} is not valid YAML: {err}") from None
    except ValidationError as err:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in err.errors())
        raise EvalFileError(f"{path.name}: {problems}") from None
    if not questions:
        raise EvalFileError(f"{path.name} has no questions.")
    return questions


_SPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Case and runs of spaces / line breaks do not matter; soft hyphens
    (from PDFs) count as nothing."""
    return _SPACE.sub(" ", (text or "").replace("\u00ad", "")).strip().lower()


def same_file(path: str, wanted: str | None) -> bool:
    if not wanted:
        return True
    wanted = wanted.replace("\\", "/").strip("/")
    return path == wanted or path.endswith("/" + wanted) or PurePosixPath(path).name == wanted


def is_answer(row: dict[str, Any], question: EvalQuestion) -> bool:
    return same_file(row.get("file_path", ""), question.file) and normalize(question.expect) in normalize(
        row.get("content", ""))


def _first(rows: list[dict[str, Any]], question: EvalQuestion) -> tuple[int | None, dict[str, Any] | None]:
    for place, row in enumerate(rows, start=1):
        if is_answer(row, question):
            return place, row
    return None, None


def in_index(db: Session, question: EvalQuestion) -> bool:
    """The expected passage is in some chunk (of the file, if given)."""
    words = [w for w in normalize(question.expect).split(" ") if w]
    query = db.query(ChunkModel.file_path, ChunkModel.content)
    if words:  # a cheap pre-filter on the longest word; the exact test below
        query = query.filter(ChunkModel.content.ilike(f"%{max(words, key=len)}%"))
    return any(is_answer({"file_path": path, "content": content}, question) for path, content in query)


def setup(db: Session, rerank_model: str | None) -> dict[str, Any]:
    """What the run measured: the index and the settings that shape it."""
    record = db.get(KnowledgeIndex, 1)
    chunks, chars = db.query(func.count(ChunkModel.id), func.avg(func.length(ChunkModel.content))).one()
    return {
        "embeddings_model": getattr(record, "embedding_model", None) or settings.DEFAULT_EMBEDDINGS_MODEL,
        "files": db.query(func.count(KnowledgeFile.file_path)).scalar() or 0,
        "chunks": chunks or 0,
        "avg_chunk_chars": round(chars or 0),
        "chunk_tokens_setting": f"{settings.DEFAULT_CHUNK_TOKENS}/{settings.DEFAULT_CHUNK_MAX_TOKENS}",
        "rerank_model": rerank_model,
    }


def evaluate_question(db: Session, question: EvalQuestion, rerank: bool = False) -> QuestionResult:
    result = QuestionResult(question=question.question, expect=question.expect, file=question.file,
                            in_index=in_index(db, question))
    vector = embeddings.embed_query(question.question)
    if question.alternatives:
        rows = knowledge_service.search_queries(db, [question.question, *question.alternatives], limit=SEARCH_DEPTH)
    else:
        rows = knowledge_service.search_hybrid(db, question.question, limit=SEARCH_DEPTH,
                                               candidates=knowledge_service.MIN_CANDIDATES, embedding=vector)
    result.search, hit = _first(rows, question)
    # Each side alone: its ranks of all chunks it brings (the fusion's order does not matter)
    sides = knowledge_service.search_hybrid(db, question.question, limit=2 * SIDE_DEPTH, candidates=SIDE_DEPTH,
                                            embedding=vector)
    answers = [row for row in sides if is_answer(row, question)]
    result.meaning = min((r["rank_vec"] for r in answers if r["rank_vec"] is not None), default=None)
    result.keywords = min((r["rank_fts"] for r in answers if r["rank_fts"] is not None), default=None)
    hit = hit or (answers[0] if answers else None)
    if hit:
        result.found_in = hit["file_path"] + (f" › {hit['header_path']}" if hit.get("header_path") else "")
    if rerank:
        candidates = knowledge_service.search_hybrid(db, question.question, limit=reranker.CANDIDATES, embedding=vector)
        result.rerank, _ = _first(reranker.rerank(question.question, candidates, len(candidates)), question)
    return result


def summarize(results: list[QuestionResult], key: str) -> Summary:
    """Over the questions whose answer is in the index: one that is in no
    chunk says something about the conversion (or the question), not about
    the search."""
    places = [getattr(r, key) for r in results if r.error is None and r.in_index]
    return Summary(
        questions=len(places),
        top1=sum(p == 1 for p in places),
        top5=sum(p is not None and p <= TOP for p in places),
        mrr=round(sum(1 / p for p in places if p) / len(places), 3) if places else 0.0,
        missing=sum(p is None for p in places),
    )


def run(project: ProjectContext, db: Session, rerank: bool = False,
        progress: Callable[[int, int, str], None] | None = None) -> EvalRun:
    questions = load_questions(project)
    if vector_index.is_empty(db):
        raise EvalFileError("The knowledge index is empty: index the knowledge folder first.")
    evaluation = EvalRun(started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         setup=setup(db, settings.rerank_model if rerank else None))
    for number, question in enumerate(questions):
        if progress:
            progress(number, len(questions), question.question)
        try:
            evaluation.results.append(evaluate_question(db, question, rerank))
        except Exception as err:  # e.g. the model is not running: the other questions still count
            evaluation.results.append(QuestionResult(question.question, question.expect, question.file,
                                                     in_index=False, error=str(err)))
    keys = ["search", "meaning", "keywords"] + (["rerank"] if rerank else [])
    evaluation.summaries = {key: summarize(evaluation.results, key) for key in keys}
    return evaluation


def save(project: ProjectContext, evaluation: EvalRun) -> Path:
    folder = runs_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = evaluation.started_at.replace(":", "").replace("-", "").replace("+0000", "Z")
    path = folder / f"{stamp}.json"
    number = 2
    while path.exists():  # two runs in the same second
        path = folder / f"{stamp}-{number}.json"
        number += 1
    path.write_text(json.dumps(evaluation.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    evaluation.path = str(path)
    return path


def previous(project: ProjectContext, before: str | None = None) -> dict[str, Any] | None:
    """The newest saved run (older than the file `before`)."""
    folder = runs_dir(project)
    files = sorted(p for p in folder.glob("*.json") if not before or p.name < Path(before).name) if folder.is_dir() else []
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8")) | {"path": str(files[-1])}
    except (OSError, json.JSONDecodeError):
        return None


def changes(evaluation: EvalRun, before: dict[str, Any]) -> list[tuple[str, int | None, int | None]]:
    """(question, place before, place now) of the search where it moved."""
    old = {r["question"]: r.get("search") for r in before.get("results", [])}
    return [(r.question, old[r.question], r.search) for r in evaluation.results
            if r.question in old and old[r.question] != r.search]
