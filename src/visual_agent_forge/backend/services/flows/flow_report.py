"""
Visual Agent Forge - Flow Run Report
====================================
A flow run in a few lines for a model: status, the review it waits for,
its result (shortened), the documents it made. Used by the get_flow_run
tool and by the note a chat session gets when a run it started stops.
"""

from __future__ import annotations

import json
import re
from typing import Any

from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunStatus

MAX_RESULT_CHARS = 1500
MAX_DOCUMENTS = 8
DOCUMENT = re.compile(r"\b((?:workbench|knowledge)/[^\s'\"`<>()\[\]|]+?\.(?:pdf|png|jpe?g|svg|docx|xlsx|csv|md))\b",
                      re.IGNORECASE)


def documents(run: FlowRunState) -> list[str]:
    """Files the run's steps name (e.g. the PDF of render_typst), each once."""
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


def shorten(value: Any, limit: int = MAX_RESULT_CHARS) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + f" … ({len(text) - limit} more characters)"


def waiting_review(run: FlowRunState) -> tuple[str, str] | None:
    """(step path, message) of the review the run waits for."""
    for path, state in run.steps.items():
        if state.status is StepRunStatus.AWAITING_INPUT:
            return path, str((state.request or {}).get("message") or "").strip()
    return None


def describe(run: FlowRunState, flow_name: str) -> str:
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
    elif run.output_error:
        parts.append(f"Its result could not be read: {run.output_error}")
    files = documents(run)
    if files:
        parts.append("Documents: " + ", ".join(files))
    return " ".join(parts)
