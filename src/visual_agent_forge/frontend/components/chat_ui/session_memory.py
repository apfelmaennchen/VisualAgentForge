"""
Visual Agent Forge - Last chat session
======================================
The Workbench opens the session that was open last (per project, per
browser: NiceGUI's user storage, a signed cookie-bound store), unless it is
opened for a given session, e.g. from the dashboard or a flow result.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

KEY = "chat_last_session"  # {project id: session id}


def _user_storage() -> MutableMapping[str, Any] | None:
    from nicegui import app

    try:
        return app.storage.user
    except (RuntimeError, AssertionError):  # outside a page (tests, background tasks)
        return None


def last_session(project_id: str, storage: MutableMapping[str, Any] | None = None) -> str | None:
    storage = _user_storage() if storage is None else storage
    if storage is None:
        return None
    value = (storage.get(KEY) or {}).get(project_id)
    return value if isinstance(value, str) and value else None


def remember_session(project_id: str, session_id: str,
                     storage: MutableMapping[str, Any] | None = None) -> None:
    storage = _user_storage() if storage is None else storage
    if storage is None or not session_id:
        return
    # Assign a new dict: the storage persists on assignment, not on nested changes
    storage[KEY] = {**(storage.get(KEY) or {}), project_id: session_id}
