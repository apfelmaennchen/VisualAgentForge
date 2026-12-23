"""
Visual Agent Forge - Errors in a model's own output
===================================================
Ollama reads a model's tool calls while it streams them and stops the
call with an error when it cannot: a tool the model invented
(`calculate` for `calculator`), arguments that are no JSON, a model
that repeats itself until Ollama's limit. These are mistakes of one
answer, not of the request: the orchestrator tells the model what went
wrong and lets it answer again, as it does for a tool that fails. Every
other error of Ollama still ends the turn.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import difflib
import re

# Answers in a row that Ollama stopped before the turn ends with the error:
# a model that fails the same way three times will not mend it
MAX_OUTPUT_RETRIES = 2

# Starts like the other notes to the model, so it is kept out of the saved history
_PREFIX = "[SYSTEM ANNOUNCEMENT: Your last answer could not be read and was dropped: "

_UNKNOWN_TOOL = re.compile(r"tool '([^']+)' not found")
_BAD_ARGUMENTS = re.compile(r"invalid arguments in call to tool \"?([\w.-]+)\"?")


def note_for_model(error: str, tool_names: list[str]) -> str | None:
    """What to tell the model when Ollama stopped its answer for a mistake
    of the answer itself; None for any other error (the turn ends with it)."""
    text = error or ""
    if found := _UNKNOWN_TOOL.search(text):
        name = found.group(1)
        close = difflib.get_close_matches(name, tool_names, n=1)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        tools = ", ".join(sorted(tool_names)) or "none"
        return (f"{_PREFIX}there is no tool '{name}'.{hint} Your tools: {tools}. "
                "Call one of them by its exact name, or answer.]")
    if found := _BAD_ARGUMENTS.search(text):
        return (f"{_PREFIX}the arguments of your call of {found.group(1)} were no valid JSON "
                f"({text.strip()[:200]}). Write the call again: one JSON object, every key and "
                'every text in double quotes, e.g. {"headers": {"User-Agent": "Mozilla/5.0"}}.]')
    if "token repeat limit" in text:
        return (f"{_PREFIX}it repeated the same words until it was stopped. Answer again, "
                "shorter, without repeating yourself.]")
    return None


def notice(error: str, retry: int) -> str:
    """For the person watching: what happened and that the model answers again."""
    return (f"Ollama stopped the model's answer ({error.strip()[:160]}); the model was told and "
            f"answers again (retry {retry} of {MAX_OUTPUT_RETRIES}).")
