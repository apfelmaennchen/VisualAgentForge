"""
Visual Agent Forge - Memory Tools
=================================
Let agents remember facts (key/value) beyond a conversation: kept for the
project, so every later session knows them (the user's name, preferences,
lasting decisions). A fact is shared by all agents, or private to the
storing agent. What was said in a conversation is in its session history
(session_history tools), not here. The user can have a fact forgotten
(memory_delete_fact). Facts stored per session before are still read in
their session (and a sub-agent's in its caller's).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Any, TypeVar

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.path_resolver import file_session_id
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import memory_service
from visual_agent_forge.backend.services.memory_service import PROJECT, SHARED

MAX_KEY_CHARS = 200
MAX_VALUE_CHARS = 20_000
MAX_KEYS = 20  # per memory_retrieve_fact call

T = TypeVar("T")


def _with_memory(project: ProjectContext, action: Callable[[Any], T]) -> T:
    """Runs `action` with its own DB session (closed afterwards)."""
    db = get_session_by_path(project.db_path)
    try:
        return action(db)
    finally:
        db.close()


def _clean_key(key: str) -> str:
    value = str(key or "").strip()
    if not value:
        raise ValueError("The key must not be empty.")
    if len(value) > MAX_KEY_CHARS:
        raise ValueError(f"The key is longer than {MAX_KEY_CHARS} characters.")
    return value


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_store_fact",
    approval_after_external=True,
    data_note='text: a confirmation',
    description=(
        "Remembers a fact under a short key, for all later conversations too (the user's name, "
        "preferences, lasting decisions); overwrites the old value. Shared facts are visible to "
        "all agents, private ones only to you. Never store passwords or other secrets."
    ),
)
def memory_store_fact(
    _project: ProjectContext,
    key: Annotated[str, Field(description="Short descriptive key, e.g. 'customer_name'")],
    value: Annotated[str, Field(description="The information to remember")],
    is_private: Annotated[
        bool, Field(default=False, description="True: only you can read it; default shared")
    ] = False,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    clean_key = _clean_key(key)
    text = str(value)
    if len(text) > MAX_VALUE_CHARS:
        raise ValueError(f"The value is longer than {MAX_VALUE_CHARS:,} characters; store a summary instead.")
    owner = _agent_id if is_private and _agent_id else SHARED
    _with_memory(_project, lambda db: memory_service.store_fact(db, PROJECT, clean_key, text, agent_id=owner))
    return f"Stored '{clean_key}' ({'private' if owner != SHARED else 'shared'})."


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_retrieve_fact",
    data_note='the stored value: JSON is read as data, otherwise text',
    description=(
        "Reads remembered facts by their keys (your private value first, then the shared one): "
        "one key, or several at once, e.g. [\"user_name\", \"user_interests\"]. Pick the keys "
        "that matter from memory_list_keys."
    ),
    read_only=True,
)
def memory_retrieve_fact(
    _project: ProjectContext,
    key: Annotated[
        list[str] | str,
        Field(description=f"Key of the fact, or a list of up to {MAX_KEYS} keys"),
    ],
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    keys = _keys(key)
    session = file_session_id(_session_id)
    values = _with_memory(_project, lambda db: {
        k: memory_service.retrieve_fact(db, session, k, agent_id=_agent_id) for k in keys
    })
    missing = [k for k in keys if values[k] is None]
    if len(keys) == 1:
        if missing:
            return f"Nothing stored under '{keys[0]}'. Use memory_list_keys to see the stored keys."
        return values[keys[0]]
    parts = [f"[{k}]\n{values[k]}" for k in keys if values[k] is not None]
    if missing:
        parts.append("Nothing stored under: " + ", ".join(missing) + " (memory_list_keys shows the stored keys).")
    return "\n\n".join(parts)


def _keys(value: list[str] | str) -> list[str]:
    """One key or several: a list, a list written as JSON text, or keys
    separated by commas (models write all three). Duplicates removed,
    order kept."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    raw = value.split(",") if isinstance(value, str) else list(value or [])
    keys = list(dict.fromkeys(_clean_key(k) for k in raw if str(k or "").strip()))
    if not keys:
        raise ValueError("Give at least one key.")
    if len(keys) > MAX_KEYS:
        raise ValueError(f"At most {MAX_KEYS} keys per call.")
    return keys


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_list_keys",
    data_note='text: the stored keys',
    description="Lists the keys of all facts you can read (shared and your private ones).",
    read_only=True,
)
def memory_list_keys(
    _project: ProjectContext,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    session = file_session_id(_session_id)
    keys = _with_memory(_project, lambda db: memory_service.list_keys(db, session, agent_id=_agent_id))
    if not keys:
        return "No facts stored yet."
    return "Stored keys: " + ", ".join(f"{k} (private)" if private else k for k, private, _ in keys)


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_delete_fact",
    data_note='text: a confirmation',
    description=(
        "Forgets a remembered fact, e.g. when the user asks you to forget something."
    ),
)
def memory_delete_fact(
    _project: ProjectContext,
    key: Annotated[str, Field(description="Key of the fact to forget")],
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    clean_key = _clean_key(key)
    session = file_session_id(_session_id)
    removed = _with_memory(_project, lambda db: memory_service.delete_fact(db, session, clean_key, agent_id=_agent_id))
    if not removed:
        return f"Nothing stored under '{clean_key}'. Use memory_list_keys to see the stored keys."
    return f"Forgot '{clean_key}'."
