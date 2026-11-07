"""
Visual Agent Forge - View memory
================================
Views open where the user left them, per project and browser (NiceGUI's
user storage): the Workbench its last session, Flows its last flow and run.
A view opened for something specific (from the dashboard, a flow result)
shows that instead, and it becomes the remembered state.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

KEY = "view_memory"  # {view: {project id: value}}


def _user_storage() -> MutableMapping[str, Any] | None:
    from nicegui import app

    try:
        return app.storage.user
    except (RuntimeError, AssertionError):  # outside a page (tests, background tasks)
        return None


def recall(view: str, project_id: str, storage: MutableMapping[str, Any] | None = None) -> Any:
    storage = _user_storage() if storage is None else storage
    if storage is None:
        return None
    return ((storage.get(KEY) or {}).get(view) or {}).get(project_id)


def forget(view: str, project_id: str, storage: MutableMapping[str, Any] | None = None) -> None:
    """Drops what a view remembered for a project (remember() ignores empty values)."""
    storage = _user_storage() if storage is None else storage
    if storage is None:
        return
    memory = dict(storage.get(KEY) or {})
    entries = dict(memory.get(view) or {})
    if entries.pop(project_id, None) is not None:
        memory[view] = entries
        storage[KEY] = memory


def remember(view: str, project_id: str, value: Any, storage: MutableMapping[str, Any] | None = None) -> None:
    storage = _user_storage() if storage is None else storage
    if storage is None or value in (None, "", {}):
        return
    memory = dict(storage.get(KEY) or {})
    memory[view] = {**(memory.get(view) or {}), project_id: value}
    # Assign a new dict: the storage persists on assignment, not on nested changes
    storage[KEY] = memory
