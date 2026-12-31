"""
Visual Agent Forge - Command Line: knowledge
============================================
`vaf knowledge reindex`, `add` and `eval`: the knowledge base from a
terminal. A command group of `vaf` (cli.py builds the parser).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from visual_agent_forge.cli import EXIT_FAILED, EXIT_OK, resolve_project
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import WEB_FOLDER


def add_parsers(sub: Any, with_project: Any) -> None:
    knowledge = sub.add_parser("knowledge", help="knowledge base").add_subparsers(dest="knowledge_command", required=True)
    reindex = with_project(knowledge.add_parser("reindex", help="(re)index the knowledge folder"))
    reindex.add_argument("--folder", help="only this sub-folder, e.g. 'contracts'")
    reindex.add_argument("--force", action="store_true",
                         help="re-index unchanged files too (e.g. after changing the embeddings model)")
    reindex.set_defaults(func=cmd_knowledge_reindex)
    add = with_project(knowledge.add_parser(
        "add", help="load a web page (Wikipedia: with tables and infobox) into the knowledge folder and index it"))
    add.add_argument("url", help="e.g. https://de.wikipedia.org/wiki/Apollo_11")
    add.add_argument("--folder", default=WEB_FOLDER, help=f"sub-folder of knowledge/ (default '{WEB_FOLDER}')")
    add.set_defaults(func=cmd_knowledge_add)
    evaluate = with_project(knowledge.add_parser(
        "eval", help=f"measure the search with the questions of {settings.KNOWLEDGE_EVAL_FILE}"))
    evaluate.add_argument("--rerank", action="store_true", help="also measure reranking (a model call per question)")
    evaluate.add_argument("--rerank-decision", action="store_true",
                          help="also measure reranking with System One (VAF_DECISION_MODEL; a call per question)")
    evaluate.add_argument("--keyword-weights", type=_weights, default=(), metavar="W,W",
                          help="also measure the search with these keyword weights (meaning = 1), e.g. 0.75,0.5,0.25")
    evaluate.add_argument("--reranker", action="store_true",
                          help="also measure reranking by a dedicated reranking model (VAF_RERANKER_MODEL)")
    evaluate.add_argument("--rerank-candidates", type=int, default=None, metavar="N",
                          help=f"how many hits the rerankings read (default VAF_RERANK_CANDIDATES, "
                          f"{settings.RERANK_CANDIDATES})")
    evaluate.add_argument("--rrf-k", type=_ks, default=(), metavar="K,K",
                          help="also measure the search with these k of the rank fusion, e.g. 10,20,30 "
                          "(with --keyword-weights: every combination)")
    evaluate.add_argument("--json", action="store_true", help="the results as JSON")
    evaluate.add_argument("--no-save", action="store_true", help="do not keep this run for comparison")
    evaluate.add_argument("--init", action="store_true", help=f"create {settings.KNOWLEDGE_EVAL_FILE} with an example")
    evaluate.add_argument("--file", help=f"another questions file instead of the project's {settings.KNOWLEDGE_EVAL_FILE}, "
                          "e.g. tests/data/hybride_suche/knowledge_eval.yaml")
    evaluate.set_defaults(func=cmd_knowledge_eval)


async def cmd_knowledge_reindex(args) -> int:
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge.ingestor import KnowledgeIngestor
    from visual_agent_forge.backend.services.knowledge.knowledge_service import normalize_sub_path

    project = resolve_project(args.project)
    folder = normalize_sub_path(args.folder).rstrip("/") if args.folder else None
    def progress(done: int, total: int, current: str | None) -> None:
        if current:
            print(f"  [{done + 1}/{total}] {current}", file=sys.stderr, flush=True)

    result = await asyncio.to_thread(
        with_knowledge, project,
        lambda db: KnowledgeIngestor(db).ingest_directory(
            Path(project.knowledge_dir), folder, force=args.force, progress=progress
        ),
    )
    if result.rebuilt:
        print(f"{result.rebuilt}: every file indexed again.")
    print(
        f"knowledge/{folder or ''}: {result.indexed} indexed, {result.skipped} unchanged, "
        f"{result.removed} removed, {len(result.errors)} failed"
    )
    for error in result.errors:
        print(f"  ✘ {error}")
    return EXIT_FAILED if result.errors else EXIT_OK


async def cmd_knowledge_add(args) -> int:
    """Loads a web page into knowledge/ and indexes its folder."""
    from visual_agent_forge.backend.services.knowledge import web_import

    project = resolve_project(args.project)
    try:
        page, result, _ = await asyncio.to_thread(web_import.add, project, args.url, args.folder, False)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    replaced = " (replaced the earlier copy)" if result.replaced else ""
    size = f"{len(page.markdown)} characters" if page.pdf is None else f"a PDF of {len(page.pdf):,} bytes"
    print(f"{page.title}: knowledge/{result.saved[0]}, {size}{replaced}")
    args.force = False
    return await cmd_knowledge_reindex(args)


def _current_chunking() -> str:
    from visual_agent_forge.backend.services.knowledge.ingestor import current_chunking

    return current_chunking()


def _weights(value: str) -> tuple[float, ...]:
    try:
        weights = tuple(float(part) for part in value.replace(";", ",").split(",") if part.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a list of numbers like 0.75,0.5") from None
    if any(w < 0 for w in weights):
        raise argparse.ArgumentTypeError("keyword weights are 0 or more")
    return weights


def _ks(value: str) -> tuple[int, ...]:
    try:
        ks = tuple(int(part) for part in value.replace(";", ",").split(",") if part.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a list of whole numbers like 10,20") from None
    if any(k < 1 for k in ks):
        raise argparse.ArgumentTypeError("k is 1 or more")
    return ks


def _place(value: int | None) -> str:
    return "–" if value is None else str(value)


def print_eval(evaluation: Any, before: dict[str, Any] | None) -> None:
    from visual_agent_forge.backend.services.knowledge import knowledge_eval

    setup = evaluation.setup
    print(f"{Path(evaluation.questions_file or settings.KNOWLEDGE_EVAL_FILE).name}: {len(evaluation.results)} questions · {setup['embeddings_model']} · "
          f"{setup['files']} files, {setup['chunks']} chunks (Ø {setup['avg_chunk_chars']} characters) · "
          f"chunk setting {setup['chunk_tokens_setting']}"
          + (f" · rerank {setup['rerank_model']}" if setup.get("rerank_model") else "")
          + (f" · rerank_decision {setup['rerank_decision_model']}" if setup.get("rerank_decision_model") else "")
          + (f" · reranker {setup['reranker_model']}" if setup.get("reranker_model") else "")
          + (f" · {setup['rerank_candidates']} candidates" if setup.get("rerank_candidates") else ""))
    current = _current_chunking()
    if setup["chunk_tokens_setting"] != current:
        print(f"  ⚠ The index was not made with the current chunk setting ({current}): "
              "`vaf knowledge reindex` first to measure it.")
    keys = list(evaluation.summaries)
    widths = {key: max(9, len(key) + 2) for key in keys}
    print("\n  " + "".join(f"{key:>{widths[key]}}" for key in keys) + "  question")
    for result in evaluation.results:
        if result.error:
            print("  " + "".join(f"{'!':>{widths[key]}}" for key in keys) + f"  {result.question}\n      error: {result.error}")
            continue
        print("  " + "".join(f"{_place(knowledge_eval.place_of(result, key)):>{widths[key]}}" for key in keys)
              + f"  {result.question}")
        for piece, near in (result.missing or {}).items():
            print(f"      ✘ \"{piece}\" is in no chunk" + (f" of {result.file}" if result.file else "")
                  + (f"; closest, in {near['file']}: \"{near['text']}\"" if near else "; no chunk has its words"))
    label = max(10, *(len(key) + 1 for key in keys))
    print(f"\n  {'':{label}}{'top 1':>8}{'top ' + str(knowledge_eval.TOP):>8}{'MRR':>7}{'not found':>11}"
          f"{'s/question':>12}")
    for key, summary in evaluation.summaries.items():
        n = summary.questions
        seconds = f"{summary.seconds:.1f}" if summary.seconds is not None else ""
        print(f"  {key:{label}}{f'{summary.top1}/{n}':>8}{f'{summary.top5}/{n}':>8}{summary.mrr:>7.2f}{summary.missing:>11}"
              f"{seconds:>12}")
    print("  (places: search = hybrid search as in the Knowledge view; meaning / keywords = each side alone; "
          "– = not among the first " f"{knowledge_eval.SEARCH_DEPTH} / {knowledge_eval.SIDE_DEPTH})")
    if any(key.startswith(("kw ", "k ")) for key in keys):
        print(f"  (the hybrid search fused otherwise: kw 0.5 = the keyword side counts 0.5, the meaning side 1; "
              f"k 10 = a place counts 1/(10 + place); search uses kw {settings.KNOWLEDGE_KEYWORD_WEIGHT:g}, "
              f"k {settings.KNOWLEDGE_RRF_K} (VAF_KNOWLEDGE_KEYWORD_WEIGHT, VAF_KNOWLEDGE_RRF_K))")
    skipped = sum(not r.in_index and not r.error for r in evaluation.results)
    if skipped:
        print(f"  {skipped} question(s) not counted: expected text in no chunk (copy the document's wording, "
              "or split the answer into a list of pieces)")
    if before:
        old = (before.get("summaries") or {}).get("search")
        new = evaluation.summaries["search"]
        if old:
            print(f"\nCompared with the run of {before.get('started_at')}: search top {knowledge_eval.TOP} "
                  f"{old['top5']} → {new.top5}, top 1 {old['top1']} → {new.top1}, MRR {old['mrr']:.2f} → {new.mrr:.2f}")
            old_setup = before.get("setup") or {}
            diff = {k: (old_setup.get(k), v) for k, v in evaluation.setup.items() if old_setup.get(k) != v}
            if diff:
                print("  setup changed: " + ", ".join(f"{k} {a} → {b}" for k, (a, b) in diff.items()))
        for question, then, now in knowledge_eval.changes(evaluation, before):
            print(f"  {_place(then):>3} → {_place(now):<3} {question}")


async def cmd_knowledge_eval(args) -> int:
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge import knowledge_eval

    project = resolve_project(args.project)
    if args.init:
        try:
            path = knowledge_eval.write_example(project)
        except knowledge_eval.EvalFileError as err:
            print(f"✘ {err}", file=sys.stderr)
            return EXIT_FAILED
        print(f"Created {path}: replace the example with your questions, then run `vaf knowledge eval`.")
        return EXIT_OK

    def progress(done: int, total: int, question: str) -> None:
        print(f"  [{done + 1}/{total}] {question}", file=sys.stderr, flush=True)

    try:
        evaluation = await asyncio.to_thread(
            with_knowledge, project, lambda db: knowledge_eval.run(project, db, rerank=args.rerank, progress=progress,
                                                          rerank_decision=args.rerank_decision,
                                                          reranker_model=args.reranker,
                                                          rerank_candidates=args.rerank_candidates,
                                                          questions_file=Path(args.file) if args.file else None,
                                                          keyword_weights=args.keyword_weights,
                                                          rrf_ks=args.rrf_k))
    except knowledge_eval.EvalFileError as err:
        print(f"✘ {err}", file=sys.stderr)
        return EXIT_FAILED
    before = knowledge_eval.previous(project, evaluation.questions_file)
    if not args.no_save:
        knowledge_eval.save(project, evaluation)
    if args.json:
        print(json.dumps(evaluation.to_json(), ensure_ascii=False, indent=2))
    else:
        print_eval(evaluation, before)
        if evaluation.path:
            print(f"\nSaved: {evaluation.path}")
    return EXIT_FAILED if any(r.error for r in evaluation.results) else EXIT_OK
