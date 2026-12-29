"""
Visual Agent Forge - Output the model wrote that never arrived
==============================================================
Ollama reads a model's answer with a parser of the model family while it
streams. qwen4's parser takes the `<tool_call>` token for the start of a
tool call even in a text about tool calls: it holds back everything after
it and, as no call comes of it, drops it without an error (a dossier on
tool-calling formats ended mid-sentence at 7,000 characters of 5,056
tokens written, 2026-12-29). Ollama still counts the tokens, so the turn
compares them with what arrived and says so instead of passing a cut
answer on as complete.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
from typing import Any

# Below this a short answer's estimate is too rough to judge
MIN_TOKENS = 200
# Text arrived of what was written: dense code or JSON comes to about two
# thirds of the estimate, so a half is lost text, not a different style
MIN_SHARE = 0.5
# Chinese, Japanese and Korean characters: about one token each
_WIDE = re.compile(r"[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]")
# Digits: Qwen and Gemma split numbers into single digits, one token each
# (a calculator call full of coordinates counted as half its tokens raised
# the notice although everything had arrived, 2026-12-29)
_DIGIT = re.compile(r"[0-9]")


def estimated_tokens(text: str) -> float:
    """Roughly 4 characters a token; a wide character or a digit one."""
    single = len(_WIDE.findall(text)) + len(_DIGIT.findall(text))
    return single + (len(text) - single) / 4


def notice(eval_tokens: int, text: str, thinking: str = "", tool_calls: list[Any] | None = None) -> str | None:
    """A notice when far fewer tokens arrived than the model wrote, else None."""
    if eval_tokens < MIN_TOKENS:
        return None
    arrived = estimated_tokens(text) + estimated_tokens(thinking)
    if tool_calls:
        arrived += estimated_tokens(json.dumps(tool_calls, ensure_ascii=False, default=str))
    if arrived >= MIN_SHARE * eval_tokens:
        return None
    return (f"The model wrote {eval_tokens:,} tokens, but only about {round(arrived):,} arrived as text: "
            "the answer may be cut off. Ollama's parser for the model can drop text it takes for the start "
            "of a tool call (qwen4 writing its <tool_call> token in a text about tool calls). "
            "Run it again, or use another model for it.")
