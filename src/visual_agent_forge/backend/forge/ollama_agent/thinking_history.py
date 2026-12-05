"""
Visual Agent Forge - Thinking of earlier turns
==============================================
Whether an agent's earlier thinking goes back to the model in the next turn
(`include_thinking_history`). Models disagree: gemma4's guidelines leave it
out; qwen3 wants it, and sending the turn back as the model saw it lets
Ollama reuse its cache (qwen3.8:27b, 2026-10-05: a follow-up's first call
4 s instead of 27 s). Most agents name `model: default`, so a fixed value in
the agent file would be wrong as soon as the default model changes: `auto`
(the default) decides by the model's family as Ollama reports it.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import httpx

from visual_agent_forge.config import settings

# Families whose guidelines leave earlier thinking out; every other family
# keeps it (a stable prefix for Ollama's cache, at the price of context)
LEFT_OUT_FAMILIES = ("gemma4",)

# family per model name, only for answers Ollama gave (a model not reachable
# now is asked again next time)
_families: dict[str, str] = {}


def model_family(model: str) -> str:
    """The family `ollama show` reports (gemma4, qwen35, inkling2_loop …);
    without an answer, the model's name without tag and namespace
    ('hf.co/x/gemma4-26b:q4' → 'gemma4-26b')."""
    if model in _families:
        return _families[model]
    try:
        response = httpx.post(f"{settings.OLLAMA_URL}/api/show", json={"model": model}, timeout=5)
        family = str(((response.json() or {}).get("details") or {}).get("family") or "")
    except (httpx.HTTPError, ValueError):
        family = ""
    if family:
        _families[model] = family
        return family
    return model.rsplit("/", 1)[-1].split(":", 1)[0]


def resolve(setting: bool | str, model: str) -> tuple[bool, str]:
    """(keep the thinking of earlier turns, how it was decided) for the
    telemetry and the bench report."""
    if isinstance(setting, bool):
        return setting, "kept" if setting else "left out"
    family = model_family(model).lower()
    keep = not any(family.startswith(name) for name in LEFT_OUT_FAMILIES)
    return keep, f"{'kept' if keep else 'left out'} (auto: {family or 'unknown'} family)"
