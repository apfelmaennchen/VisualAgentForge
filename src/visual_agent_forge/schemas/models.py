"""
Visual Agent Forge - Model Helpers
==================================
Shared rules about model names, used by backend and frontend.

Ollama cloud models run on ollama.com, forwarded by the local Ollama
server after `ollama signin`; they are recognised by their "-cloud" tag
suffix (e.g. "gpt-oss:120b-cloud"). Prompts sent to them leave the machine,
so projects must allow them explicitly (ALLOW_CLOUD_MODELS=true in the
project's .env).
"""

from __future__ import annotations

import re

CLOUD_SETTING = "ALLOW_CLOUD_MODELS"

_CLOUD = re.compile(r"(?:^|[:\-])cloud$", re.IGNORECASE)


def is_cloud_model(model: str | None) -> bool:
    """True for Ollama cloud models ("gpt-oss:120b-cloud", "kimi-k2:1t-cloud")."""
    return bool(model) and bool(_CLOUD.search(str(model).strip()))


def cloud_allowed(value: str | None) -> bool:
    """Value of ALLOW_CLOUD_MODELS -> allowed? Default: not allowed."""
    return str(value or "").strip().lower() in ("true", "1", "yes", "on")
