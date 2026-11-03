"""
Visual Agent Forge - Model Helpers
==================================
Shared rules about model names, used by backend and frontend.

Ollama cloud models run on ollama.com, forwarded by the local Ollama
server after `ollama signin`; they are recognised by their "-cloud" tag
suffix (e.g. "gpt-oss:120b-cloud"). Prompts sent to them leave the machine,
so projects must allow them explicitly (ALLOW_CLOUD_MODELS=true in the
project's .env).

Model aliases: an agent file may say ``model: default``,
``model: default-vision`` or ``model: default-builder`` instead of a model
name; they stand for the app settings VAF_DEFAULT_MODEL,
VAF_DEFAULT_VISION_MODEL and VAF_BUILDER_MODEL. The example agents use
them, so they run with whatever model the user has pulled.
"""

from __future__ import annotations

import re

CLOUD_SETTING = "ALLOW_CLOUD_MODELS"

_CLOUD = re.compile(r"(?:^|[:\-])cloud$", re.IGNORECASE)


def is_cloud_model(model: str | None) -> bool:
    """True for Ollama cloud models ("gpt-oss:120b-cloud", "kimi-k2:1t-cloud")."""
    return bool(model) and bool(_CLOUD.search(str(model).strip()))


DEFAULT_ALIAS = "default"
VISION_ALIAS = "default-vision"
BUILDER_ALIAS = "default-builder"
MODEL_ALIASES = (DEFAULT_ALIAS, VISION_ALIAS, BUILDER_ALIAS)


def resolve_model(model: str | None, default_model: str, vision_model: str, builder_model: str) -> str:
    """Model name for an agent's `model` value (aliases resolved; empty
    means the default model)."""
    name = str(model or "").strip()
    if not name or name.lower() == DEFAULT_ALIAS:
        return default_model
    if name.lower() == VISION_ALIAS:
        return vision_model
    if name.lower() == BUILDER_ALIAS:
        return builder_model
    return name


def cloud_allowed(value: str | None) -> bool:
    """Value of ALLOW_CLOUD_MODELS -> allowed? Default: not allowed."""
    return str(value or "").strip().lower() in ("true", "1", "yes", "on")
