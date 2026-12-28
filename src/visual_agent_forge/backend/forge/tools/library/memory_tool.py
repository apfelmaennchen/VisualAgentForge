"""
Visual Agent Forge - Memory Tools
=================================
Let agents remember facts (key/value). Shared facts are kept for the
project: every agent knows them in every later conversation (the user's
name, place, language; rules for how to work). Private facts are the
storing agent's notes for this conversation, deleted with it: the
top-level session, so a sub-agent shares its caller's and the passes of a
flow's loop share their run's (a pass's own session, '<run>/<loop>_<i>',
is for its files). What was said in a conversation is in its
session history (session_history tools), not here. The user can have a
fact forgotten (memory_delete_fact).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Any, TypeVar

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import memory_service
from visual_agent_forge.backend.services.memory_service import SHARED

MAX_KEY_CHARS = 200
MAX_VALUE_CHARS = 20_000
MAX_KEYS = 20  # per memory_retrieve_fact call
# memory_list_keys shows a value up to this length: a rule the user gave
# ("answer briefly") is then in front of the model from the first turn,
# not only if it thinks of reading it
SHOWN_VALUE_CHARS = 200

T = TypeVar("T")


def _with_memory(project: ProjectContext, action: Callable[[Any], T]) -> T:
    """Runs `action` with its own DB session (closed afterwards)."""
    db = get_session_by_path(project.db_path)
    try:
        return action(db)
    finally:
        db.close()


def _memory_session(session_id: str) -> str:
    """The conversation a private fact belongs to: the top-level session.
    Only sub-agents ('<session>/sub_<id>') and loop passes
    ('<session>/<loop>_<i>') add parts after a '/'."""
    return str(session_id or "").split("/")[0]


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
        "Remembers a fact under a short key; overwrites the old value. Private by default: only you "
        "read it, in this conversation (notes for the task at hand); it goes with the conversation. "
        "is_private=false keeps it for the project, known to all agents in every later conversation: "
        "facts about the user (name, place, language) and rules for how to work (key 'rule_…', one "
        "short sentence). Never store passwords or other secrets."
    ),
)
def memory_store_fact(
    _project: ProjectContext,
    key: Annotated[str, Field(description="Short descriptive key, e.g. 'customer_name'")],
    value: Annotated[str, Field(description="The information to remember")],
    is_private: Annotated[
        bool, Field(default=True, description="False: kept for the project, shared with all agents; default private (only you, this conversation)")
    ] = True,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    clean_key = _clean_key(key)
    text = str(value)
    if len(text) > MAX_VALUE_CHARS:
        raise ValueError(f"The value is longer than {MAX_VALUE_CHARS:,} characters; store a summary instead.")
    session = _memory_session(_session_id)
    if is_private and _agent_id and _agent_id != SHARED:
        _with_memory(_project, lambda db: memory_service.store_fact(db, session, clean_key, text, agent_id=_agent_id))
        return f"Stored '{clean_key}' (private, for this conversation)."
    _with_memory(_project, lambda db: memory_service.share_fact(db, session, clean_key, text, agent_id=_agent_id))
    return f"Stored '{clean_key}' (shared, kept for the project)."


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
    session = _memory_session(_session_id)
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
    data_note='text: the stored keys, each with its value when that is short',
    description=(
        "Lists the facts you can read (the shared ones and your private ones of this conversation): "
        "each key with its value when "
        f"that is short (up to {SHOWN_VALUE_CHARS} characters); read longer ones with memory_retrieve_fact."
    ),
    read_only=True,
)
def memory_list_keys(
    _project: ProjectContext,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    session = _memory_session(_session_id)

    def listed(db: Any) -> list[tuple[str, bool, str | None]]:
        return [(k, private, memory_service.retrieve_fact(db, session, k, agent_id=_agent_id))
                for k, private, _ in memory_service.list_keys(db, session, agent_id=_agent_id)]

    facts = _with_memory(_project, listed)
    if not facts:
        return "No facts stored yet."
    lines = []
    for key, private, value in facts:
        name = f"{key} (private)" if private else key
        text = " ".join(str(value or "").split())
        lines.append(f"- {name}: {text}" if len(text) <= SHOWN_VALUE_CHARS
                     else f"- {name}: ({len(text):,} characters, read it with memory_retrieve_fact)")
    return f"Stored facts ({len(facts)}):\n" + "\n".join(lines)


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
    session = _memory_session(_session_id)
    removed = _with_memory(_project, lambda db: memory_service.delete_fact(db, session, clean_key, agent_id=_agent_id))
    if not removed:
        return f"Nothing stored under '{clean_key}'. Use memory_list_keys to see the stored keys."
    return f"Forgot '{clean_key}'."
