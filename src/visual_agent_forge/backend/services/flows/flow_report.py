"""
Visual Agent Forge - Flow Run Report
====================================
A flow run in a few lines for a model: status, the review it waits for,
its result (a long one as its start, its end and its sections), the
documents it made. Used by the get_flow_run
tool and by the note a chat session gets when a run it started stops;
get_flow_run also pages through a whole result or a step's result, so an
agent can discuss what a flow found.
"""

from __future__ import annotations

import json
import re
from typing import Any

from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunStatus

MAX_RESULT_CHARS = 1500
# A long result shows its start and its end: a dossier, a report or minutes
# end with their conclusion (the check, the sources not used), and from the
# start alone Trico explained a dossier he had not read
HEAD_CHARS = 500
TAIL_CHARS = 1000
MAX_SECTIONS = 30
HEADING = re.compile(r"^(#{1,6})\s+\S.*$", re.MULTILINE)
PAGE_CHARS = 6000  # what get_flow_run reads at once (about 1,700 tokens)
MAX_DOCUMENTS = 8
# Files a run made land in its work folder; a knowledge/ path in a step's
# result is a source it read (a dossier's documents were listed as made)
DOCUMENT = re.compile(r"\b(workbench/[^\s'\"`<>()\[\]|]+?\.(?:pdf|png|jpe?g|svg|docx|xlsx|csv|md))\b",
                      re.IGNORECASE)


def documents(run: FlowRunState) -> list[str]:
    """Files the run made that its steps name (e.g. the PDF of render_typst,
    in the work folder), each once."""
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            for path in DOCUMENT.findall(value):
                if path not in found:
                    found.append(path)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk([run.output, [state.result for state in run.steps.values()]])
    return found[:MAX_DOCUMENTS]


def as_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, default=str)


def shorten(value: Any, limit: int = MAX_RESULT_CHARS) -> str:
    """A result as it is, or its start and its end with what lies between
    (the same text page() reads on from, so 'start' fits)."""
    text = as_text(value)
    if len(text) <= limit:
        return text
    head = text[:HEAD_CHARS]
    tail_from = len(text) - TAIL_CHARS
    line = text.find("\n", tail_from)
    if 0 <= line < tail_from + 200:
        tail_from = line + 1  # the end from a line's start, not mid-word
    left_out = tail_from - HEAD_CHARS
    return (f"{head} … ({left_out:,} characters left out: start={HEAD_CHARS} reads them) … "
            f"{text[tail_from:]}")


def sections(value: Any) -> list[str]:
    """The headings of a Markdown result, the ones `find` can fetch."""
    return [m.group(0).lstrip("#").strip() for m in HEADING.finditer(as_text(value))][:MAX_SECTIONS]


def page(value: Any, start: int, more: str, size: int = PAGE_CHARS) -> str:
    """`size` characters of a result from `start` on (get_flow_run sizes
    them to the agent's context), and how to go on (`more` with `{next}`
    for the next start): a model reads a long result whole, piece by
    piece, instead of a cut-off first part."""
    text = as_text(value)
    if start >= len(text):
        return f"Nothing from character {start} on: the result has {len(text):,} characters."
    if start == 0 and len(text) > size:
        # The first page of a long text brings its end along (a report's
        # check, a dossier's sources not used) and its sections: Trico read
        # a dossier's first page as the whole and counted sources from it
        cut = size - TAIL_CHARS
        tail_from = len(text) - TAIL_CHARS
        line = text.find("\n", tail_from)
        if 0 <= line < tail_from + 200:
            tail_from = line + 1
        heads = sections(text)
        outline = f"\n[Its sections (find='<heading>' reads one): {' · '.join(heads)}]" if heads else ""
        return (f"{text[:cut]}\n… [characters {cut:,}–{tail_from:,} of {len(text):,} left out here; go on with "
                f"{more.format(next=cut)}; the end follows] …\n{text[tail_from:]}{outline}")
    end = min(start + size, len(text))
    piece = text[start:end]
    if end < len(text):
        return f"{piece}\n… [characters {start:,}–{end:,} of {len(text):,}; go on with {more.format(next=end)}]"
    return piece if start == 0 else f"{piece}\n[characters {start:,}–{end:,} of {len(text):,}, the end]"


FIND_WINDOW = 1500  # characters on each side of a hit in text without headings


def find_parts(text: str, term: str) -> str | None:
    """The parts of a result that hold `term` (case ignored): in Markdown
    the section under the nearest heading above each hit (with its
    sub-sections), else the text around each hit. One summary among 22
    took an agent six rounds of paging; this is one."""
    lower, needle = text.lower(), term.lower().strip()
    if not needle:
        return None
    hits = [m.start() for m in re.finditer(re.escape(needle), lower)]
    if not hits:
        return None
    headings = [(m.start(), len(m.group(1))) for m in HEADING.finditer(text)]
    spans: list[tuple[int, int]] = []
    for hit in hits:
        above = [(pos, level) for pos, level in headings if pos <= hit]
        if above:
            pos, level = above[-1]
            end = next((p for p, lv in headings if p > pos and lv <= level), len(text))
            spans.append((pos, end))
        else:
            spans.append((max(0, hit - FIND_WINDOW), min(len(text), hit + len(needle) + FIND_WINDOW)))
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return "\n\n…\n\n".join(text[start:end].strip() for start, end in merged)


def is_long(run: FlowRunState) -> bool:
    """A result the report shows shortened."""
    return run.output is not None and len(as_text(run.output)) > MAX_RESULT_CHARS


def steps_with_results(run: FlowRunState) -> list[str]:
    """Top-level step ids first, then the paths inside loops and sub-flows."""
    top = [step for step in run.top_level_steps if run.results.get(step) is not None]
    inner = [path for path, state in run.steps.items() if path not in top and state.result is not None]
    return top + inner


def waiting_review(run: FlowRunState) -> tuple[str, str] | None:
    """(step path, message) of the review the run waits for (not the
    condition or loop around it, which waits too and has no message)."""
    for path, state in run.steps.items():
        if state.status is StepRunStatus.AWAITING_INPUT and state.step_type == "hitl":
            return path, str((state.request or {}).get("message") or "").strip()
    return None


def describe(run: FlowRunState, flow_name: str, with_steps: bool = False) -> str:
    """The run in a few lines; `with_steps` (get_flow_run) adds how to read
    the whole result and the steps' results."""
    head = f"Flow '{flow_name}' (execution_id {run.execution_id})"
    status = run.status
    if status is FlowRunStatus.AWAITING_INPUT:
        path, message = waiting_review(run) or ("?", "")
        text = f"{head} waits for the user's review in the Flows view (step '{path}')"
        return text + (f": {message}" if message else ".")
    if status is FlowRunStatus.FAILED:
        return f"{head} failed: {run.error or 'unknown error'}"
    if status is FlowRunStatus.CANCELLED:
        return f"{head} was cancelled."
    if status in (FlowRunStatus.RUNNING, FlowRunStatus.PAUSED):
        return f"{head} is {status.value} (step {run.current_index + 1} of {run.total_steps})."
    parts = [f"{head} completed."]
    if run.output is not None:
        parts.append(f"Result: {shorten(run.output)}")
        if with_steps and len(as_text(run.output)) > MAX_RESULT_CHARS:
            heads = sections(run.output)
            if heads:
                parts.append(f"Its sections (get_flow_run with find='<heading>' reads one): {' · '.join(heads)}.")
    elif run.output_error:
        parts.append(f"Its result could not be read: {run.output_error}")
    files = documents(run)
    if files:
        parts.append("Documents: " + ", ".join(files))
    if with_steps:
        top = [step for step in run.top_level_steps if run.results.get(step) is not None]
        if top:
            parts.append(f"Steps with results (get_flow_run with step='<id>'): {', '.join(top)}; "
                         "inside loops their paths, e.g. 'loop[0].step'.")
    return " ".join(parts)
