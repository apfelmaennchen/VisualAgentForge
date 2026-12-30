#!/usr/bin/env python3
"""
Visual Agent Forge - Ollama against an OpenAI-compatible server
===============================================================
The same agent turn sent to Ollama (/api/chat) or to an OpenAI-compatible
server such as Gufo (/v1/chat/completions), shaped like a VAF chat: a
long system prompt with tools and a question (about 6,500 tokens), then
the model's answer and a long tool result or document (about 5,000
tokens), then a short follow-up. Each call reports time to first token,
reading (only the tokens really read, not those from the cache),
writing, and how much of the prompt came from the cache.

Run one server at a time (they share the memory), each run appends one
line to a results file, and `table` puts the runs side by side:

    python3 scripts/backend_compare.py run ollama --model qwen4 --think low
    python3 scripts/backend_compare.py run ollama --model qwen4 --think low --option draft_num_predict=2
    python3 scripts/backend_compare.py run openai --url http://127.0.0.1:8081 \\
        --model Qwen4-35B-A3B --think low --label "Gufo qwen4-35b-a3b-q4"
    python3 scripts/backend_compare.py table

Ollama: the model is unloaded first, so the first call is a cold start;
num_ctx and num_gpu 99 as VAF's agents send them.
An OpenAI server keeps its model loaded; its load time is not measured.
Every run starts with a new line in the system prompt, so no cache of an
earlier run helps. Thinking: Ollama's `think` (on, off, low, medium,
high); an OpenAI server gets `reasoning_effort` (low, medium, high) or
`chat_template_kwargs.enable_thinking` (on, off), whatever it makes of
them: the reasoning tokens in the report show it.

Standard library only (python3, no VAF environment needed).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs" / "concepts"
RESULTS = Path("backend_compare.jsonl")
CHARS_PER_TOKEN = 4

TOOLS = [
    {"type": "function", "function": {
        "name": "get_weather", "description": "Current weather for a city: temperature in °C, conditions.",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}},
    {"type": "function", "function": {
        "name": "read_document", "description": "Reads a document of the project's knowledge folder as Markdown.",
        "parameters": {"type": "object", "properties": {"file_path": {"type": "string", "description": "e.g. 'guides/flows.md'"}},
                       "required": ["file_path"]}}},
    {"type": "function", "function": {
        "name": "calculator", "description": "Evaluates an arithmetic expression, e.g. '2 * (3 + 4)'.",
        "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}},
]

QUESTION = ("Read the document guides/flows.md with read_document and summarize it in five short "
            "bullet points for someone who has never built a flow.")
FOLLOW_UP = "Which of these points matters most for a beginner? Two sentences."


def text_of(tokens: int, *names: str) -> str:
    """About `tokens` tokens of real English text from VAF's docs."""
    text = "\n\n".join((DOCS / name).read_text(encoding="utf-8") for name in names)
    return text[: tokens * CHARS_PER_TOKEN]


def post(url: str, body: dict) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=1800) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        sys.exit(f"{url}: HTTP {err.code}: {err.read().decode(errors='replace')[:2000]}")
    except urllib.error.URLError as err:
        sys.exit(f"{url}: {err.reason} (is the server running? use 127.0.0.1 rather than localhost)")


class Ollama:
    def __init__(self, url: str, model: str, think: str | None, context: int, max_tokens: int,
                 options: dict | None = None):
        self.url, self.model, self.context, self.max_tokens = url.rstrip("/"), model, context, max_tokens
        self.options = options or {}
        self.think = {None: None, "on": True, "off": False}.get(think, think)
        self.previous = (0, 0)  # prompt and answer tokens of the call before: in the cache

    def unload(self) -> None:
        post(f"{self.url}/api/generate", {"model": self.model, "keep_alive": 0})

    def call(self, messages: list[dict]) -> tuple[dict, dict]:
        body = {"model": self.model, "messages": messages, "tools": TOOLS, "stream": False,
                # num_gpu 99 as VAF's agents set it: without it Ollama guesses the layers for
                # the GPU from its VRAM, and with 512 MiB VRAM (all GTT) put part on the CPU
                "options": {"num_ctx": self.context, "num_gpu": 99, "num_predict": self.max_tokens, **self.options}}
        if self.think is not None:
            body["think"] = self.think
        started = time.monotonic()
        r = post(f"{self.url}/api/chat", body)
        wall = time.monotonic() - started
        prompt, written = r.get("prompt_eval_count", 0), r.get("eval_count", 0)
        # Ollama counts the whole prompt; what was new since the call before had to be read.
        # A template that drops earlier thinking leaves out part of the answer: then at
        # least the prompt before was cached
        before, answer = self.previous
        if before and prompt >= before + answer:
            read = prompt - before - answer
        elif before and prompt > before:
            read = prompt - before
        else:
            read = prompt
        self.previous = (prompt, written)
        load = r.get("load_duration", 0) / 1e9
        prefill = r.get("prompt_eval_duration", 0) / 1e9
        message = r.get("message", {})
        stats = {"prompt": prompt, "read": read, "cached": prompt - read, "prefill_s": prefill,
                 "written": written, "reasoning": None, "generate_s": r.get("eval_duration", 0) / 1e9,
                 "load_s": load, "ttft_s": load + prefill, "wall_s": wall,
                 "tool_calls": [c["function"]["name"] for c in message.get("tool_calls") or []]}
        return message, stats

    def assistant(self, message: dict) -> dict:
        # The answer goes back as VAF sends it for qwen: with its thinking
        out = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("thinking"):
            out["thinking"] = message["thinking"]
        if message.get("tool_calls"):
            out["tool_calls"] = message["tool_calls"]
        return out

    def tool_result(self, message: dict, text: str) -> dict:
        return {"role": "tool", "content": text, "tool_name": message["tool_calls"][0]["function"]["name"]}


class OpenAI:
    def __init__(self, url: str, model: str, think: str | None, context: int, max_tokens: int):
        self.url, self.model, self.max_tokens, self.think = url.rstrip("/"), model, max_tokens, think

    def unload(self) -> None:
        pass  # a server of its own: the model stays loaded

    def call(self, messages: list[dict]) -> tuple[dict, dict]:
        body = {"model": self.model, "messages": messages, "tools": TOOLS, "stream": False, "max_tokens": self.max_tokens}
        if self.think in ("low", "medium", "high"):
            body["reasoning_effort"] = self.think
        elif self.think in ("on", "off"):
            body["chat_template_kwargs"] = {"enable_thinking": self.think == "on"}
        started = time.monotonic()
        r = post(f"{self.url}/v1/chat/completions", body)
        wall = time.monotonic() - started
        usage, timings = r.get("usage", {}), r.get("timings", {})
        prompt = usage.get("prompt_tokens", 0)
        cached = timings.get("cache_n", usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)) or 0
        read = timings.get("prompt_n", prompt - cached)
        ttft = usage.get("gufo", {}).get("ttft_ms")
        message = r["choices"][0]["message"]
        stats = {"prompt": prompt, "read": read, "cached": cached, "prefill_s": timings.get("prompt_ms", 0) / 1000,
                 "written": usage.get("completion_tokens", 0),
                 "reasoning": usage.get("completion_tokens_details", {}).get("reasoning_tokens"),
                 "generate_s": timings.get("predicted_ms", 0) / 1000, "load_s": None,
                 "ttft_s": ttft / 1000 if ttft is not None else timings.get("prompt_ms", 0) / 1000, "wall_s": wall,
                 "tool_calls": [c["function"]["name"] for c in message.get("tool_calls") or []]}
        if usage.get("draft_tokens"):
            stats["draft"] = f"{usage.get('draft_tokens_accepted', 0)}/{usage['draft_tokens']}"
        return message, stats

    def assistant(self, message: dict) -> dict:
        out = {"role": "assistant", "content": message.get("content")}
        if message.get("reasoning_content"):
            out["reasoning_content"] = message["reasoning_content"]
        if message.get("tool_calls"):
            out["tool_calls"] = message["tool_calls"]
        return out

    def tool_result(self, message: dict, text: str) -> dict:
        return {"role": "tool", "content": text, "tool_call_id": message["tool_calls"][0]["id"]}


def parse_option(text: str) -> tuple[str, object]:
    """key=value with the value as a number or true/false where it is one."""
    key, sep, value = text.partition("=")
    if not sep or not key:
        sys.exit(f"--option {text}: expected key=value")
    if value.lower() in ("true", "false"):
        return key, value.lower() == "true"
    for kind in (int, float):
        try:
            return key, kind(value)
        except ValueError:
            pass
    return key, value


def run(args: argparse.Namespace) -> None:
    url = args.url or ("http://127.0.0.1:11434" if args.backend == "ollama" else "http://127.0.0.1:8080")
    options = dict(parse_option(o) for o in args.option)
    if options and args.backend != "ollama":
        sys.exit("--option is for Ollama's options; an OpenAI server sets them at its start.")
    backend = (Ollama(url, args.model, args.think, args.context, args.max_tokens, options) if args.backend == "ollama"
               else OpenAI(url, args.model, args.think, args.context, args.max_tokens))
    # A new first line: no cache of an earlier run counts
    system = (f"Run {uuid.uuid4()}.\nYou are a helpful assistant of Visual Agent Forge. Use the tools when "
              "they help; answer in English.\n\n# Reference\n\n" + text_of(args.prompt_tokens, "tools.md", "knowledge.md"))
    document = text_of(args.result_tokens, "flows.md")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": QUESTION}]
    calls = []
    backend.unload()
    print(f"{args.label or args.model}: ", end="", flush=True, file=sys.stderr)

    def step(turn: int) -> dict:
        message, stats = backend.call(messages)
        stats["turn"] = turn
        calls.append(stats)
        print(".", end="", flush=True, file=sys.stderr)
        return message

    # Turn 1: the question, then the document (as a tool result if the model asked for it)
    message = step(1)
    messages.append(backend.assistant(message))
    if message.get("tool_calls"):
        messages.append(backend.tool_result(message, document))
    else:
        messages.append({"role": "user", "content": "Here is guides/flows.md:\n\n" + document})
    message = step(1)
    messages.append(backend.assistant(message))
    # Turn 2: a follow-up; the conversation so far should come from the cache
    messages.append({"role": "user", "content": FOLLOW_UP})
    step(2)
    print(file=sys.stderr)

    record = {"label": args.label or f"{args.backend} {args.model}" + (f", think={args.think}" if args.think else "")
              + "".join(f", {k}={v}" for k, v in options.items()), "options": options,
              "backend": args.backend, "model": args.model, "think": args.think, "context": args.context,
              "date": datetime.now().astimezone().isoformat(timespec="seconds"), "calls": calls}
    with Path(args.results).open("a", encoding="utf-8") as out:
        out.write(json.dumps(record) + "\n")
    for c in calls:
        print(f"  turn {c['turn']}: prompt {c['prompt']:,} ({c['cached']:,} from the cache, {c['read']:,} read "
              f"in {c['prefill_s']:.1f} s) · first token after {c['ttft_s']:.1f} s · {c['written']:,} written "
              f"in {c['generate_s']:.1f} s" + (f" · tools {', '.join(c['tool_calls'])}" if c["tool_calls"] else "")
              + (f" · draft {c['draft']}" if c.get("draft") else ""))
    print(f"Saved to {args.results}")


def fmt_range(values: list[float], unit: str, digits: int = 0) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    lo, hi = min(values), max(values)
    low, high = f"{lo:,.{digits}f}", f"{hi:,.{digits}f}"
    return (low if low == high else f"{low}–{high}") + f" {unit}"


def table(args: argparse.Namespace) -> None:
    runs = [json.loads(line) for line in Path(args.results).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not runs:
        sys.exit(f"{args.results} has no runs.")
    rows: dict[str, list[str]] = {}
    for r in runs:
        calls = r["calls"]
        first, later = calls[0], calls[1:]
        values = {
            "Load (cold start)": f"{first['load_s']:.1f} s" if first["load_s"] is not None else "– (stays loaded)",
            "First token, cold": f"{first['ttft_s']:.1f} s",
            "First token, later calls": fmt_range([c["ttft_s"] for c in later], "s", 1),
            "Prefill (read, not cached)": fmt_range(
                [c["read"] / c["prefill_s"] for c in calls if c["prefill_s"] > 0 and c["read"] > 200], "T/s"),
            "Generation": fmt_range([c["written"] / c["generate_s"] for c in calls if c["generate_s"] > 0], "T/s"),
            "From the cache": " / ".join(f"{c['cached'] / c['prompt']:.0%}" if c["prompt"] else "–" for c in calls),
            "Written (reasoning)": " / ".join(f"{c['written']:,}" + (f" ({c['reasoning']:,})" if c["reasoning"] else "")
                                              for c in calls),
            "Total": f"{sum(c['wall_s'] for c in calls):.1f} s",
        }
        for name, value in values.items():
            rows.setdefault(name, []).append(value)
    print("| Metric | " + " | ".join(r["label"] for r in runs) + " |")
    print("|---" * (len(runs) + 1) + "|")
    for name, values in rows.items():
        print(f"| {name} | " + " | ".join(values) + " |")
    print(f"\nThree calls per run: question ({runs[0]['calls'][0]['prompt']:,} tokens), document or tool result, "
          "follow-up. Prefill: calls that read more than 200 new tokens. From the cache: per call.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("License:")[0].split("=\n", 1)[1].strip(), formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="one run against one server")
    r.add_argument("backend", choices=["ollama", "openai"])
    r.add_argument("--model", required=True)
    r.add_argument("--url", help="default http://127.0.0.1:11434 (ollama), http://127.0.0.1:8080 (openai)")
    r.add_argument("--think", choices=["on", "off", "low", "medium", "high"])
    r.add_argument("--context", type=int, default=32768, help="Ollama's num_ctx; an OpenAI server sets it at its start")
    r.add_argument("--max-tokens", type=int, default=2048, help="most tokens a call may write (default 2048)")
    r.add_argument("--prompt-tokens", type=int, default=6500, help="about this many tokens of reference text")
    r.add_argument("--result-tokens", type=int, default=5000, help="about this many tokens of document")
    r.add_argument("--option", action="append", default=[], metavar="KEY=VALUE",
                   help="an Ollama option, e.g. draft_num_predict=2 (repeatable; Ollama only)")
    r.add_argument("--label", help="the column's name in the table")
    r.add_argument("--results", default=str(RESULTS))
    t = sub.add_parser("table", help="the runs of the results file side by side")
    t.add_argument("--results", default=str(RESULTS))
    args = parser.parse_args()
    run(args) if args.command == "run" else table(args)


if __name__ == "__main__":
    main()
