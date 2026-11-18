"""
Visual Agent Forge - The Last Model Call of a Job
=================================================
What a job really sent the model, for the telemetry's "What the model
got": the history as fit_history shortened it, the system prompt, the
tools, the options. Kept in memory for the newest jobs of this process
only, never written anywhere: a request holds the whole conversation, and
looking at it is for now, not a log.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from visual_agent_forge.schemas.jobs import ModelRequest, ModelRequestMessage

KEPT_JOBS = 200

_requests: OrderedDict[str, ModelRequest] = OrderedDict()
_lock = threading.Lock()


def _get(item: Any, key: str, default: Any = None) -> Any:
    return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)


def _tool_name(tool: Any) -> str:
    function = _get(tool, "function")
    return str(_get(function, "name", "") if function is not None else getattr(tool, "__name__", "") or "")


def _message(message: Any) -> ModelRequestMessage:
    calls = []
    for call in _get(message, "tool_calls") or []:
        function = _get(call, "function") or {}
        arguments = _get(function, "arguments") or {}
        calls.append({"name": str(_get(function, "name", "")),
                      "arguments": dict(arguments) if hasattr(arguments, "keys") else arguments})
    return ModelRequestMessage(
        role=str(_get(message, "role", "")),
        content=str(_get(message, "content") or ""),
        thinking=str(_get(message, "thinking") or ""),
        tool_calls=calls,
        tool_name=str(_get(message, "tool_name") or ""),
        images=len(_get(message, "images") or []),
    )


def by_turn(messages: list[ModelRequestMessage], turns: list[int]) -> list[ModelRequestMessage]:
    """Marks each message with the earlier turn it comes from. Every earlier
    turn starts with its prompt, one user message, and the history comes
    before this answer's prompt: so the user messages in order are the
    earlier turns, then this answer (what follows its prompt, notes of the
    orchestrator included, is this answer)."""
    pending, current, in_answer = list(turns), None, False
    for message in messages:
        if message.role == "system":
            continue
        if message.role == "user" and not in_answer:
            if pending:
                current = pending.pop(0)
            else:
                current, in_answer = None, True
        message.turn = current
    return messages


def record(job_id: str, request: dict[str, Any], turns: list[int] | None = None) -> None:
    """Keeps a copy of a call's arguments; the conversation list goes on
    growing in the orchestrator, so it is copied now. `turns`: the earlier
    turns sent along, in order."""
    with _lock:
        calls = _requests[job_id].calls + 1 if job_id in _requests else 1
        _requests[job_id] = ModelRequest(
            job_id=job_id,
            model=str(request.get("model") or ""),
            at=datetime.now(timezone.utc),
            calls=calls,
            options=dict(request.get("options") or {}),
            think=request.get("think"),
            json_format=bool(request.get("format")),
            tools=[_tool_name(t) for t in request.get("tools") or []],
            messages=by_turn([_message(m) for m in request.get("messages") or []], turns or []),
            earlier_turns=list(turns or []),
        )
        _requests.move_to_end(job_id)
        while len(_requests) > KEPT_JOBS:
            _requests.popitem(last=False)


def last(job_id: str) -> ModelRequest | None:
    with _lock:
        return _requests.get(job_id)


class RecordingClient:
    """An Ollama client that notes each chat call of one job, then makes it
    as it is: the orchestrator stays untouched."""

    def __init__(self, client: Any, job_id: str, turns: list[int] | None = None) -> None:
        self._client = client
        self._job_id = job_id
        self._turns = list(turns or [])

    def chat(self, **kwargs: Any) -> Any:
        try:
            record(self._job_id, kwargs, self._turns)
        except Exception:  # looking at a request must never cost the turn
            pass
        return self._client.chat(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)
