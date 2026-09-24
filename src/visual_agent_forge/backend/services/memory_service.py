"""
Visual Agent Forge - Memory Service
===================================
Key/value facts per session, either shared by all agents of the session
or private to one agent (agent_id). Private facts win over shared ones
with the same key. Module functions that get the DB session, like
db_services: the caller owns the session.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.memory import SHARED, SessionMemoryModel

__all__ = ["SHARED", "list_keys", "retrieve_fact", "store_fact"]


def store_fact(db: Session, session_id: str, key: str, value: str, agent_id: str = SHARED) -> None:
    item = db.get(SessionMemoryModel, (session_id, agent_id, key))
    if item:
        item.value = value
    else:
        db.add(SessionMemoryModel(session_id=session_id, agent_id=agent_id, key=key, value=value))
    db.commit()


def retrieve_fact(db: Session, session_id: str, key: str, agent_id: str = SHARED) -> str | None:
    """The agent's private value, else the shared one."""
    for owner in dict.fromkeys([agent_id, SHARED]):
        item = db.get(SessionMemoryModel, (session_id, owner, key))
        if item is not None:
            return item.value
    return None


def list_keys(db: Session, session_id: str, agent_id: str = SHARED) -> list[tuple[str, bool]]:
    """(key, is_private) of the shared facts and the agent's private facts."""
    rows = db.execute(
        select(SessionMemoryModel.key, SessionMemoryModel.agent_id)
        .where(
            SessionMemoryModel.session_id == session_id,
            SessionMemoryModel.agent_id.in_([agent_id, SHARED]),
        )
        .order_by(SessionMemoryModel.key)
    ).all()
    private = {key for key, owner in rows if owner != SHARED}
    return [(key, key in private) for key in dict.fromkeys(key for key, _ in rows)]
