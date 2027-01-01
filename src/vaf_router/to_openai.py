"""
VAF Router - Ollama's requests as OpenAI's
==========================================
Turns the body of Ollama's /api/chat and /api/embed into one for
/v1/chat/completions and /v1/embeddings. Pure functions: the server
module sends what they return.

What has no counterpart is said, not dropped: an unknown field or
option, or a num_ctx above the server's context, is an error (the agent
would count on room it does not have). Only the options that describe
how Ollama itself loads a model (num_gpu, num_thread ...) are left out:
a server of the OpenAI API sets those at its own start, and they change
no answer.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from typing import Any

CHAT_FIELDS = {"model", "messages", "tools", "stream", "format", "options", "think", "keep_alive"}
EMBED_FIELDS = {"model", "input", "truncate", "options", "keep_alive", "dimensions"}

# Ollama option -> OpenAI field (llama-server and Gufo take the same names)
SAMPLING = {
    "temperature": "temperature",
    "top_p": "top_p",
    "top_k": "top_k",
    "min_p": "min_p",
    "seed": "seed",
    "stop": "stop",
    "repeat_penalty": "repeat_penalty",
    "repeat_last_n": "repeat_last_n",
    "presence_penalty": "presence_penalty",
    "frequency_penalty": "frequency_penalty",
}
# FastFlowLM's own names, and what it drops without a word (its docs:
# unknown fields and `stop` are ignored): refused here instead
FLM_NAMES = {"repeat_penalty": "repetition_penalty"}
FLM_IGNORED = {"stop"}
# How Ollama loads and runs a model on its own machine
LOADING = {"num_gpu", "num_thread", "num_batch", "main_gpu", "use_mmap", "use_mlock", "low_vram",
           "numa", "num_keep", "f16_kv", "vocab_only", "draft_num_predict"}

_IMAGE_TYPES = ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"), (b"GIF8", "image/gif"),
                (b"RIFF", "image/webp"))


class RequestError(ValueError):
    """A request the router cannot pass on as it is meant: 400 to the client."""


def _unknown(body: dict[str, Any], known: set[str], path: str) -> None:
    extra = sorted(set(body) - known)
    if extra:
        raise RequestError(f"{path}: the router cannot pass {', '.join(extra)} to an OpenAI server "
                           f"(it takes {', '.join(sorted(known))}).")


def _image_url(data: str) -> str:
    """Ollama sends bare base64; OpenAI wants a data URL with the type."""
    import base64

    if data.startswith("data:"):
        return data
    try:
        head = base64.b64decode(data[:24] + "=" * (-len(data[:24]) % 4))
    except ValueError as error:
        raise RequestError("An image is not base64.") from error
    kind = next((t for magic, t in _IMAGE_TYPES if head.startswith(magic)), "image/png")
    return f"data:{kind};base64,{data}"


def _arguments(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value if value is not None else {}, ensure_ascii=False)


def messages(history: list[dict[str, Any]], thinking: bool = True) -> list[dict[str, Any]]:
    """Ollama's history without call ids: each call gets one, and each tool
    message the id of the open call of its name (else the oldest open one),
    as Ollama's templates pair them by order. `thinking`: earlier thinking
    goes back as reasoning_content (llama-server and Gufo read it; other
    servers may refuse the field)."""
    out: list[dict[str, Any]] = []
    open_calls: list[tuple[str, str]] = []  # (id, name) not answered yet
    for index, message in enumerate(history):
        role = message.get("role")
        content = message.get("content") or ""
        if role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": content}
            if thinking and message.get("thinking"):
                # llama-server and Gufo read it back, so the cache keeps the turn
                entry["reasoning_content"] = message["thinking"]
            calls = []
            for number, call in enumerate(message.get("tool_calls") or []):
                function = call.get("function") or {}
                call_id = call.get("id") or f"call_{index}_{number}"
                name = str(function.get("name") or "")
                calls.append({"id": call_id, "type": "function",
                              "function": {"name": name, "arguments": _arguments(function.get("arguments"))}})
                open_calls.append((call_id, name))
            if calls:
                entry["tool_calls"] = calls
            out.append(entry)
        elif role == "tool":
            name = str(message.get("tool_name") or message.get("name") or "")
            if not open_calls:
                raise RequestError(f"Message {index}: a tool result without a call before it.")
            match = next((c for c in open_calls if c[1] == name), open_calls[0])
            open_calls.remove(match)
            out.append({"role": "tool", "tool_call_id": match[0], "content": content})
        elif role in ("system", "user", "developer"):
            images = message.get("images") or []
            if images:
                parts: list[dict[str, Any]] = [{"type": "text", "text": content}] if content else []
                parts += [{"type": "image_url", "image_url": {"url": _image_url(str(i))}} for i in images]
                out.append({"role": role, "content": parts})
            else:
                out.append({"role": role, "content": content})
        else:
            raise RequestError(f"Message {index}: role '{role}' is unknown.")
    return out


def _options(options: dict[str, Any], context: int | None, flm: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in (options or {}).items():
        if flm and key in FLM_IGNORED:
            raise RequestError(f"Option '{key}' is not applied by FastFlowLM (it would be ignored there).")
        if key in SAMPLING:
            out[FLM_NAMES.get(key, SAMPLING[key]) if flm else SAMPLING[key]] = value
        elif key == "num_predict":
            if isinstance(value, int) and value > 0:
                out["max_tokens"] = value
        elif key == "num_ctx":
            if context and isinstance(value, int) and value > context:
                raise RequestError(f"num_ctx {value} is more than this server's context ({context} tokens, "
                                   "set at its start): lower the agent's num_ctx or start the server with more.")
        elif key not in LOADING:
            raise RequestError(f"Option '{key}' has no counterpart on an OpenAI server.")
    return out


def _think(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if value is True:
        return {"reasoning_effort": "medium"}
    if value is False:
        return {"reasoning_effort": "none"}
    if isinstance(value, str) and value in ("low", "medium", "high", "max", "minimal", "xhigh"):
        return {"reasoning_effort": value}
    raise RequestError(f"think '{value}' is unknown; true, false, low, medium or high.")


def _format(value: Any) -> dict[str, Any]:
    if value in (None, ""):
        return {}
    if value == "json":
        return {"response_format": {"type": "json_object"}}
    if isinstance(value, dict):
        return {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": value}}}
    raise RequestError("format must be 'json' or a JSON schema.")


def chat(body: dict[str, Any], model: str, context: int | None, thinking_history: bool = True,
         flm: bool = False) -> dict[str, Any]:
    """The /v1/chat/completions body for Ollama's /api/chat body. `model`:
    the name on the server (empty: its only model); `context`: its context
    size if known, to check num_ctx against; `flm`: FastFlowLM's names."""
    _unknown(body, CHAT_FIELDS, "/api/chat")
    out: dict[str, Any] = {"messages": messages(list(body.get("messages") or []), thinking_history)}
    if model:
        out["model"] = model
    stream = body.get("stream", True)  # Ollama streams unless told not to
    out["stream"] = bool(stream)
    if stream:
        out["stream_options"] = {"include_usage": True}
    if body.get("tools"):
        out["tools"] = body["tools"]
    out.update(_options(dict(body.get("options") or {}), context, flm))
    out.update(_think(body.get("think")))
    out.update(_format(body.get("format")))
    return out


def embed(body: dict[str, Any], model: str) -> dict[str, Any]:
    _unknown(body, EMBED_FIELDS, "/api/embed")
    inputs = body.get("input")
    if isinstance(inputs, str):
        inputs = [inputs]
    if not isinstance(inputs, list) or not inputs:
        raise RequestError("/api/embed needs input: a text or a list of texts.")
    out: dict[str, Any] = {"input": inputs}
    if model:
        out["model"] = model
    if body.get("dimensions"):
        out["dimensions"] = body["dimensions"]
    if body.get("truncate") is not None:
        out["truncate"] = bool(body["truncate"])
    return out
