"""
VAF Router - OpenAI's answers as Ollama's
=========================================
Turns the server-sent events of /v1/chat/completions into Ollama's
NDJSON chunks, piece by piece as they come: text and thinking at once,
tool calls whole (OpenAI streams their arguments in pieces per index,
Ollama hands on complete calls with the arguments as an object).

The counts in the last chunk are what Ollama reports: the whole prompt
(llama-server's and Gufo's `timings`: prompt_n read now plus cache_n
from the cache; else `usage.prompt_tokens`), the tokens written, and the
times where the server sends them. A server that sends no times leaves
them out: no made-up values.

A call of a tool the request did not offer, or arguments that are no
JSON, end the stream with the error Ollama gives for them, so a client
that handles Ollama's (VAF tells the model and lets it answer again)
handles the router's alike.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


class ModelOutputError(Exception):
    """The model's answer cannot be read; the text is Ollama's for the case."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _reasoning(delta: dict[str, Any]) -> str:
    # llama-server and Gufo: reasoning_content; vLLM and others: reasoning
    return str(delta.get("reasoning_content") or delta.get("reasoning") or "")


def _done_reason(finish: str | None) -> str:
    # Ollama ends a turn with tool calls as 'stop' too
    return "length" if finish == "length" else "stop"


def parse_calls(calls: list[dict[str, Any]], offered: set[str] | None) -> list[dict[str, Any]]:
    """Whole OpenAI tool calls as Ollama's: arguments as an object."""
    out = []
    for call in calls:
        function = call.get("function") or {}
        name = str(function.get("name") or "")
        if offered is not None and name not in offered:
            raise ModelOutputError(f"tool '{name}' not found")
        raw = function.get("arguments")
        if isinstance(raw, dict):
            arguments = raw
        else:
            text = str(raw or "").strip()
            try:
                arguments = json.loads(text) if text else {}
            except json.JSONDecodeError as error:
                raise ModelOutputError(f'invalid arguments in call to tool "{name}": {error.msg}: {text[:200]}') \
                    from error
            if not isinstance(arguments, dict):
                raise ModelOutputError(f'invalid arguments in call to tool "{name}": not a JSON object')
        out.append({"function": {"name": name, "arguments": arguments}})
    return out


def final_counts(usage: dict[str, Any] | None, timings: dict[str, Any] | None,
                 started: float, load: float = 0.0) -> dict[str, Any]:
    """Ollama's counts and times (nanoseconds) of the last chunk; `load`:
    seconds a local Gufo or FastFlowLM took to start for this request."""
    usage = usage or {}
    timings = timings or {}
    out: dict[str, Any] = {"total_duration": int((time.perf_counter() - started) * 1e9),
                           "load_duration": int(load * 1e9)}
    if "prompt_n" in timings:
        out["prompt_eval_count"] = int(timings.get("prompt_n") or 0) + int(timings.get("cache_n") or 0)
    elif "prompt_tokens" in usage:
        out["prompt_eval_count"] = int(usage["prompt_tokens"] or 0)
    if "predicted_n" in timings:
        out["eval_count"] = int(timings["predicted_n"] or 0)
    elif "completion_tokens" in usage:
        out["eval_count"] = int(usage["completion_tokens"] or 0)
    if "prompt_ms" in timings:
        out["prompt_eval_duration"] = int(float(timings["prompt_ms"] or 0) * 1e6)
    elif "prefill_duration_ttft" in usage:  # FastFlowLM: seconds, in usage
        out["prompt_eval_duration"] = int(float(usage["prefill_duration_ttft"] or 0) * 1e9)
    if "predicted_ms" in timings:
        out["eval_duration"] = int(float(timings["predicted_ms"] or 0) * 1e6)
    elif "decoding_duration" in usage:
        out["eval_duration"] = int(float(usage["decoding_duration"] or 0) * 1e9)
    if usage.get("load_duration"):
        # FastFlowLM loads a model on demand and says how long it took; a
        # local one started for this request adds its own start before
        out["load_duration"] = int((load + float(usage["load_duration"])) * 1e9)
    return out


@dataclass
class StreamTranslator:
    """One streamed answer: feed each event's data, then finish()."""
    model: str
    offered: set[str] | None = None  # tool names of the request; None: no check
    started: float = field(default_factory=time.perf_counter)
    load: float = 0.0
    _calls: dict[int, dict[str, Any]] = field(default_factory=dict)
    _finish: str | None = None
    _usage: dict[str, Any] | None = None
    _timings: dict[str, Any] | None = None
    _calls_sent: bool = False

    def _chunk(self, message: dict[str, Any]) -> dict[str, Any]:
        return {"model": self.model, "created_at": now(), "message": {"role": "assistant", **message},
                "done": False}

    def _flush_calls(self) -> list[dict[str, Any]]:
        if self._calls_sent or not self._calls:
            return []
        self._calls_sent = True
        calls = [self._calls[i] for i in sorted(self._calls)]
        return [self._chunk({"content": "", "tool_calls": parse_calls(calls, self.offered)})]

    def feed(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        """Ollama's chunks for one event (often one, none for a piece of a call)."""
        if event.get("error"):
            error = event["error"]
            raise ModelOutputError(str(error.get("message") if isinstance(error, dict) else error))
        if event.get("usage"):
            self._usage = event["usage"]
        if event.get("timings"):
            self._timings = event["timings"]
        out: list[dict[str, Any]] = []
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            thinking = _reasoning(delta)
            content = str(delta.get("content") or "")
            if thinking or content:
                message: dict[str, Any] = {"content": content}
                if thinking:
                    message["thinking"] = thinking
                out.append(self._chunk(message))
            for piece in delta.get("tool_calls") or []:
                index = int(piece.get("index", len(self._calls)))
                call = self._calls.setdefault(index, {"id": "", "function": {"name": "", "arguments": ""}})
                call["id"] = piece.get("id") or call["id"]
                function = piece.get("function") or {}
                call["function"]["name"] += str(function.get("name") or "")
                arguments = function.get("arguments")
                if isinstance(arguments, dict):
                    call["function"]["arguments"] = arguments
                elif arguments:
                    call["function"]["arguments"] += str(arguments)
            if choice.get("finish_reason"):
                self._finish = choice["finish_reason"]
                out += self._flush_calls()
        return out

    def finish(self) -> list[dict[str, Any]]:
        """The calls not sent yet and Ollama's last chunk with the counts."""
        out = self._flush_calls()
        last = {"model": self.model, "created_at": now(), "message": {"role": "assistant", "content": ""},
                "done": True, "done_reason": _done_reason(self._finish)}
        last.update(final_counts(self._usage, self._timings, self.started, self.load))
        return [*out, last]


def chat_response(body: dict[str, Any], model: str, offered: set[str] | None, started: float,
                  load: float = 0.0) -> dict[str, Any]:
    """An answer not streamed (stream: false) as Ollama's."""
    choice = (body.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    out_message: dict[str, Any] = {"role": "assistant", "content": str(message.get("content") or "")}
    thinking = _reasoning(message)
    if thinking:
        out_message["thinking"] = thinking
    if message.get("tool_calls"):
        out_message["tool_calls"] = parse_calls(message["tool_calls"], offered)
    out = {"model": model, "created_at": now(), "message": out_message, "done": True,
           "done_reason": _done_reason(choice.get("finish_reason"))}
    out.update(final_counts(body.get("usage"), body.get("timings"), started, load))
    return out


def embed_response(body: dict[str, Any], model: str, started: float) -> dict[str, Any]:
    data = sorted(body.get("data") or [], key=lambda item: item.get("index", 0))
    usage = body.get("usage") or {}
    return {"model": model, "embeddings": [item.get("embedding") for item in data],
            "total_duration": int((time.perf_counter() - started) * 1e9), "load_duration": 0,
            "prompt_eval_count": int(usage.get("prompt_tokens") or 0)}


def parse_sse_line(line: str) -> dict[str, Any] | None | str:
    """One line of a server-sent-events stream: the event's data, 'DONE' at
    the end, None for anything else (comments, heartbeats, event names)."""
    line = line.strip()
    if not line.startswith("data:"):
        return None
    data = line[len("data:"):].strip()
    if data == "[DONE]":
        return "DONE"
    if not data:
        return None
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as error:
        raise ModelOutputError(f"the server sent no JSON: {data[:200]}") from error
    return parsed if isinstance(parsed, dict) else None
