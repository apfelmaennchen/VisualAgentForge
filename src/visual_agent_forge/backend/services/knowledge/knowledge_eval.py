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
- rerank (optional, a model call per question): its place after reranking
  by the chat model; rerank_decision (optional): after reranking by System
  One (the decision model, one yes/no question per candidate);
- in index: whether the expected passage is in any chunk at all (if not,
  the document was converted or chunked badly, not searched badly).

The right chunk is the one that contains `expect` (case, spaces and line
breaks do not matter), in `file` if given. `expect` may be a list: answers
an LLM puts together from several passages (three names, a figure and its
unit in different sentences). Each piece is looked for on its own, and the
question's place is how far down the hits one must read to have them all
(the worst of their places). Each run is saved in
.forge/evals/ with the settings it ran with, and compared with the run
before.

Call from worker threads: embeddings and reranking are blocking.
"""

from __future__ import annotations

import json
import re
import time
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
from visual_agent_forge.backend.services.knowledge import (
    embeddings,
    ingestor,
    knowledge_service,
    markdown_cleanup,
    reranker,
    vector_index,
)
from visual_agent_forge.config import settings

SEARCH_DEPTH = 20  # places of the hybrid search looked at (the view shows up to 20)
SIDE_DEPTH = 200  # places per side looked at for meaning / keywords
TOP = 5  # "found": among the first TOP hits, what an agent usually reads

EXAMPLE = """\
# Questions with a known answer, to measure the knowledge search:
#   vaf knowledge eval            (add --rerank and/or --rerank-decision to
#                                  measure reranking too)
#
# question:     asked as a person would ask it
# expect:       a few words of the answer as they are in the document; the
#               chunk containing them is the right hit (case, spaces and
#               Markdown links do not matter). Keep it short: a rebuild with another chunk
#               size must not cut it in two.
#               An answer made of several passages is a list: each piece is
#               looked for on its own (they may be in different chunks).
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
  - question: Wie hießen die drei Besatzungsmitglieder?
    expect: [Armstrong, Aldrin, Collins]
"""


class EvalFileError(ValueError):
    """The question file is missing or invalid; the message says why."""


@dataclass
class QuestionResult:
    question: str
    expect: str | list[str]
    file: str | None
    in_index: bool  # every expected piece is in some chunk
    search: int | None = None  # place in the hybrid search (None: not within SEARCH_DEPTH)
    meaning: int | None = None
    keywords: int | None = None
    rerank: int | None = None
    rerank_decision: int | None = None
    reranker: int | None = None  # a dedicated reranking model (VAF_RERANKER_MODEL)
    # Seconds a reranking took for this question ("rerank" -> 7.9)
    seconds: dict[str, float] = field(default_factory=dict)
    # The hybrid search's place fused otherwise ("kw 0.5", "k 10", "k 10 kw 0.5" -> place)
    weighted: dict[str, int | None] = field(default_factory=dict)
    found_in: str | None = None  # the right chunk's file and heading
    error: str | None = None
    # Pieces of `expect` in no chunk, each with the chunk text closest to it
    # piece -> the closest passage {file, text}, None if no chunk shares its words
    missing: dict[str, dict[str, str] | None] = field(default_factory=dict)


@dataclass
class Summary:
    questions: int
    top1: int
    top5: int
    mrr: float  # mean of 1/place (0 when not found): 1.0 = always first
    missing: int  # rank is None
    seconds: float | None = None  # mean per question (rerankings only)


@dataclass
class EvalRun:
    started_at: str
    setup: dict[str, Any]
    # The questions it asked: the project's file, or another one (--file);
    # a run is compared only with runs of the same file
    questions_file: str = ""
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


def load_questions(project: ProjectContext, path: Path | None = None) -> list[EvalQuestion]:
    """The project's knowledge_eval.yaml, or another questions file (e.g. a
    test set in VAF's source: tests/data/hybride_suche/knowledge_eval.yaml)."""
    if path is not None:
        path = Path(path).expanduser()
        if not path.is_file():
            raise EvalFileError(f"There is no questions file {path}.")
    else:
        path = eval_file(project)
        if not path.is_file():
            raise EvalFileError(f"No {path.name} in the project; `vaf knowledge eval --init` creates one with an "
                                "example (or pass another questions file with --file).")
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
_MARKS = re.compile(r"[*_\\]")


def normalize(text: str) -> str:
    """Case and runs of spaces / line breaks do not matter; soft hyphens
    (from PDFs) count as nothing. Markdown does not count either: a link is
    its text, emphasis marks go, so an answer copied from the page as one
    reads it is found in a Markdown file's chunk ([Hydrazin](https://…))."""
    text = markdown_cleanup.unlink((text or "").replace("\u00ad", ""))
    return _SPACE.sub(" ", _MARKS.sub("", text)).strip().lower()


def compact(text: str) -> str:
    """For finding a piece: without any spaces, so a space a conversion lost
    or added (21,6kg, catadioptriccassegrain) does not hide the answer."""
    return _SPACE.sub("", normalize(text))


def same_file(path: str, wanted: str | None) -> bool:
    if not wanted:
        return True
    wanted = wanted.replace("\\", "/").strip("/")
    return path == wanted or path.endswith("/" + wanted) or PurePosixPath(path).name == wanted


def pieces(question: EvalQuestion) -> list[str]:
    return [question.expect] if isinstance(question.expect, str) else list(question.expect)


def contains(row: dict[str, Any], piece: str, file: str | None) -> bool:
    return same_file(row.get("file_path", ""), file) and compact(piece) in compact(row.get("content", ""))


def is_answer(row: dict[str, Any], question: EvalQuestion) -> bool:
    """The chunk holds the whole expected answer (every piece)."""
    return all(contains(row, piece, question.file) for piece in pieces(question))


def place(rows: list[dict[str, Any]], question: EvalQuestion) -> tuple[int | None, dict[str, Any] | None]:
    """How far down `rows` one reads to have every piece (None: not all
    there), and the first row with a piece."""
    places = []
    for piece in pieces(question):
        found = next((n for n, row in enumerate(rows, start=1) if contains(row, piece, question.file)), None)
        if found is None:
            return None, None
        places.append(found)
    return max(places), rows[min(places) - 1]


def side_place(rows: list[dict[str, Any]], question: EvalQuestion, key: str) -> int | None:
    """The same for one side's ranks (`rank_vec`, `rank_fts`) of the rows."""
    places = []
    for piece in pieces(question):
        ranks = [row[key] for row in rows if row.get(key) is not None and contains(row, piece, question.file)]
        if not ranks:
            return None
        places.append(min(ranks))
    return max(places)


_WORD = re.compile(r"\w{3,}")


def missing_pieces(db: Session, question: EvalQuestion) -> dict[str, dict[str, str] | None]:
    """Pieces of `expect` that are in no chunk (of the file), each with an
    excerpt of the chunk sharing most of its words, to copy the document's
    own wording from ("2 Stunden und 31 Minuten", not "2 Stunden 31 Minuten")."""
    missing: dict[str, dict[str, str] | None] = {}
    for piece in pieces(question):
        words = sorted(set(_WORD.findall(normalize(piece))), key=len, reverse=True)
        query = db.query(ChunkModel.file_path, ChunkModel.content)
        if words:  # a cheap pre-filter on the longest word; the exact test below
            query = query.filter(ChunkModel.content.ilike(f"%{words[0]}%"))
        rows = [{"file_path": path, "content": content} for path, content in query]
        if any(contains(row, piece, question.file) for row in rows):
            continue
        missing[piece] = closest(db, piece, question.file, question.question)
    return missing


def closest(db: Session, piece: str, file: str | None, question: str = "") -> dict[str, str] | None:
    """The passage most like the missing piece, to copy the document's own
    wording from: {file, text}. Its words count twice, the question's own
    (4+ letters) once, so a piece the document words differently still
    leads to the right passage. Words match at a word start only: "eca"
    is not in "became", "water" not in "rainwater"."""
    answer = set(_WORD.findall(normalize(piece)))
    context = {w for w in _WORD.findall(normalize(question)) if len(w) >= 4} - answer
    if not answer and not context:
        return None
    patterns = {word: re.compile(rf"\b{re.escape(word)}") for word in answer | context}
    best: tuple[int, str, str, set[str]] | None = None
    for path, content in db.query(ChunkModel.file_path, ChunkModel.content):
        if not same_file(path, file):
            continue
        text = normalize(content)
        found = {word for word, pattern in patterns.items() if pattern.search(text)}
        score = 2 * len(found & answer) + len(found & context)
        if score and (best is None or score > best[0]):
            best = (score, path, text, found)
    if best is None:
        return None
    _, path, text, found = best
    # The stretch around the first of the piece's words it has (else the question's)
    anchors = [patterns[w].search(text).start() for w in (found & answer or found)]
    start = max(min(anchors) - 40, 0)
    excerpt = ("…" if start else "") + text[start:start + 160] + ("…" if start + 160 < len(text) else "")
    return {"file": path, "text": excerpt}


def setup(db: Session, rerank_model: str | None, rerank_decision_model: str | None = None,
          reranker_model: str | None = None, rerank_candidates: int | None = None) -> dict[str, Any]:
    """What the run measured: the index and the settings that shape it."""
    record = db.get(KnowledgeIndex, 1)
    chunks, chars = db.query(func.count(ChunkModel.id), func.avg(func.length(ChunkModel.content))).one()
    return {
        "embeddings_model": getattr(record, "embedding_model", None) or settings.DEFAULT_EMBEDDINGS_MODEL,
        "files": db.query(func.count(KnowledgeFile.file_path)).scalar() or 0,
        "chunks": chunks or 0,
        "avg_chunk_chars": round(chars or 0),
        "chunk_tokens_setting": index_chunking(db),
        "keyword_weight": settings.KNOWLEDGE_KEYWORD_WEIGHT,
        "rrf_k": settings.KNOWLEDGE_RRF_K,
        "rerank_model": rerank_model,
        **({"rerank_decision_model": rerank_decision_model} if rerank_decision_model else {}),
        **({"reranker_model": reranker_model} if reranker_model else {}),
        **({"rerank_candidates": rerank_candidates} if rerank_candidates else {}),
    }


def index_chunking(db: Session) -> str:
    """How the indexed files were cut (not the current setting: the index
    may be older): one value, or the values with their number of files."""
    counts = dict(db.query(KnowledgeFile.chunking, func.count(KnowledgeFile.file_path))
                  .filter(KnowledgeFile.error.is_(None)).group_by(KnowledgeFile.chunking).all())
    names = {value or "unknown (indexed before VAF recorded it)": n for value, n in counts.items()}
    if len(names) <= 1:
        return next(iter(names), ingestor.current_chunking())
    return "mixed: " + "; ".join(f"{name} ({n} files)" for name, n in sorted(names.items(), key=lambda x: -x[1]))


def fusion_variants(keyword_weights: tuple[float, ...] = (), rrf_ks: tuple[int, ...] = ()
                    ) -> list[tuple[str, float, int]]:
    """(column, keyword weight, k) for every combination asked for; what is
    not asked for stays as set (VAF_KNOWLEDGE_KEYWORD_WEIGHT / _RRF_K)."""
    weights = keyword_weights or (settings.KNOWLEDGE_KEYWORD_WEIGHT,)
    ks = rrf_ks or (settings.KNOWLEDGE_RRF_K,)
    if not keyword_weights and not rrf_ks:
        return []
    return [(" ".join(([f"k {k}"] if rrf_ks else []) + ([f"kw {w:g}"] if keyword_weights else [])), w, k)
            for k in ks for w in weights]


def place_of(result: QuestionResult, key: str) -> int | None:
    """A column of the table: a field, or the search fused otherwise ("kw 0.5", "k 10")."""
    return result.weighted.get(key) if key.startswith(("kw ", "k ")) else getattr(result, key)


def reweighted(rows: list[dict[str, Any]], weight: float, k: int) -> list[dict[str, Any]]:
    """The search's rows fused again with another keyword weight and k."""
    return sorted(rows, key=lambda row: -knowledge_service.fused_score(row.get("rank_vec"), row.get("rank_fts"),
                                                                       weight, k))


def evaluate_question(db: Session, question: EvalQuestion, rerank: bool = False,
                      rerank_decision: bool = False, variants: list[tuple[str, float, int]] | None = None,
                      reranker_model: bool = False, rerank_candidates: int | None = None) -> QuestionResult:
    missing = missing_pieces(db, question)
    result = QuestionResult(question=question.question, expect=question.expect, file=question.file,
                            in_index=not missing, missing=missing)
    vector = embeddings.embed_query(question.question)
    if question.alternatives:
        rows = knowledge_service.search_queries(db, [question.question, *question.alternatives], limit=SEARCH_DEPTH)
    else:
        rows = knowledge_service.search_hybrid(db, question.question, limit=SEARCH_DEPTH,
                                               candidates=knowledge_service.MIN_CANDIDATES, embedding=vector)
    result.search, hit = place(rows, question)
    # Each side alone: its ranks of all chunks it brings (the fusion's order does not matter)
    sides = knowledge_service.search_hybrid(db, question.question, limit=2 * SIDE_DEPTH, candidates=SIDE_DEPTH,
                                            embedding=vector)
    if variants:
        # Every candidate of both sides, as the search fuses them; then each
        # variant orders them (the question alone, without its alternatives)
        pool = knowledge_service.search_hybrid(db, question.question, limit=2 * knowledge_service.MIN_CANDIDATES,
                                               candidates=knowledge_service.MIN_CANDIDATES, embedding=vector)
        for key, weight, k in variants:
            result.weighted[key], _ = place(reweighted(pool, weight, k)[:SEARCH_DEPTH], question)
    result.meaning = side_place(sides, question, "rank_vec")
    result.keywords = side_place(sides, question, "rank_fts")
    hit = hit or next((row for row in sides if any(contains(row, p, question.file) for p in pieces(question))), None)
    if hit:
        result.found_in = hit["file_path"] + (f" › {hit['header_path']}" if hit.get("header_path") else "")
    modes = [(key, mode) for key, mode, wanted in (("rerank", "model", rerank), ("rerank_decision", "decision",
                                                                                   rerank_decision),
                                                   ("reranker", "reranker", reranker_model)) if wanted]
    if modes:
        # The same candidates for all, as the Knowledge view hands them over
        candidates = knowledge_service.search_hybrid(
            db, question.question, limit=rerank_candidates or settings.RERANK_CANDIDATES, embedding=vector)
        for key, mode in modes:
            started = time.monotonic()
            ranked = reranker.by_mode(mode)(question.question, candidates, len(candidates))
            result.seconds[key] = round(time.monotonic() - started, 2)
            setattr(result, key, place(ranked, question)[0])
    return result


def summarize(results: list[QuestionResult], key: str) -> Summary:
    """Over the questions whose answer is in the index: one that is in no
    chunk says something about the conversion (or the question), not about
    the search."""
    places = [place_of(r, key) for r in results if r.error is None and r.in_index]
    return Summary(
        questions=len(places),
        top1=sum(p == 1 for p in places),
        top5=sum(p is not None and p <= TOP for p in places),
        mrr=round(sum(1 / p for p in places if p) / len(places), 3) if places else 0.0,
        missing=sum(p is None for p in places),
        seconds=(round(sum(times) / len(times), 1)
                 if (times := [r.seconds[key] for r in results if key in r.seconds]) else None),
    )


def run(project: ProjectContext, db: Session, rerank: bool = False,
        progress: Callable[[int, int, str], None] | None = None, rerank_decision: bool = False,
        questions_file: Path | None = None, keyword_weights: tuple[float, ...] = (),
        rrf_ks: tuple[int, ...] = (), reranker_model: bool = False,
        rerank_candidates: int | None = None) -> EvalRun:
    questions = load_questions(project, questions_file)
    if vector_index.is_empty(db):
        raise EvalFileError("The knowledge index is empty: index the knowledge folder first.")
    evaluation = EvalRun(started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         setup=setup(db, settings.rerank_model if rerank else None,
                                     settings.DECISION_MODEL if rerank_decision else None,
                                     settings.RERANKER_MODEL if reranker_model else None,
                                     (rerank_candidates or settings.RERANK_CANDIDATES)
                                     if rerank or rerank_decision or reranker_model else None),
                         questions_file=file_label(questions_file))
    variants = fusion_variants(keyword_weights, rrf_ks)
    for number, question in enumerate(questions):
        if progress:
            progress(number, len(questions), question.question)
        try:
            evaluation.results.append(evaluate_question(db, question, rerank, rerank_decision, variants,
                                                        reranker_model, rerank_candidates))
        except Exception as err:  # e.g. the model is not running: the other questions still count
            evaluation.results.append(QuestionResult(question.question, question.expect, question.file,
                                                     in_index=False, error=str(err)))
    keys = (["search"] + [key for key, _, _ in variants] + ["meaning", "keywords"]
            + (["rerank"] if rerank else [])
            + (["rerank_decision"] if rerank_decision else []) + (["reranker"] if reranker_model else []))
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


def file_label(path: Path | None) -> str:
    """How a run names its questions file: the project's by its name, any
    other by its full path (runs of different files are not compared)."""
    return str(Path(path).expanduser().resolve()) if path is not None else settings.KNOWLEDGE_EVAL_FILE


def previous(project: ProjectContext, questions_file: str | None = None,
             before: str | None = None) -> dict[str, Any] | None:
    """The newest saved run of the same questions file (older than the
    file `before`). Runs from before --file asked the project's file."""
    wanted = questions_file or settings.KNOWLEDGE_EVAL_FILE
    folder = runs_dir(project)
    files = sorted(p for p in folder.glob("*.json") if not before or p.name < Path(before).name) if folder.is_dir() else []
    for path in reversed(files):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (data.get("questions_file") or settings.KNOWLEDGE_EVAL_FILE) == wanted:
            return data | {"path": str(path)}
    return None


def changes(evaluation: EvalRun, before: dict[str, Any]) -> list[tuple[str, int | None, int | None]]:
    """(question, place before, place now) of the search where it moved."""
    old = {r["question"]: r.get("search") for r in before.get("results", [])}
    return [(r.question, old[r.question], r.search) for r in evaluation.results
            if r.question in old and old[r.question] != r.search]
