"""
Visual Agent Forge - Memory Service
===================================
Key/value facts of an agent. Shared facts are kept for the project
(session id PROJECT) and read by every agent in every conversation, e.g.
the user's name. Private facts belong to one agent (agent_id) and one
session: notes for the conversation at hand, deleted with it. Private
facts win over shared ones with the same key, the session's over the
project's. (Private facts stored for the project from 2026-09-24 to
2026-12-28 are read in every session of their agent.) Module functions
that get the DB session, like db_services: the caller owns the session.
"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.memory import SHARED, SessionMemoryModel

__all__ = ["PROJECT", "SHARED", "delete_fact", "list_keys", "retrieve_fact", "share_fact", "store_fact"]

# The "session" of the shared facts, kept for the whole project; no real session id
# starts with "@" (they are folder names in the workbench)
PROJECT = "@project"


def store_fact(db: Session, session_id: str, key: str, value: str, agent_id: str = SHARED) -> None:
    item = db.get(SessionMemoryModel, (session_id, agent_id, key))
    if item:
        item.value = value
    else:
        db.add(SessionMemoryModel(session_id=session_id, agent_id=agent_id, key=key, value=value))
    db.commit()


def share_fact(db: Session, session_id: str, key: str, value: str, agent_id: str) -> None:
    """Keeps a fact for the project, shared by all agents. The agent's own
    private value of the key goes: it would win over the new one."""
    db.execute(delete(SessionMemoryModel).where(
        SessionMemoryModel.session_id.in_([session_id, PROJECT]),
        SessionMemoryModel.agent_id == agent_id,
        SessionMemoryModel.agent_id != SHARED,
        SessionMemoryModel.key == key,
    ))
    store_fact(db, PROJECT, key, value)


def retrieve_fact(db: Session, session_id: str, key: str, agent_id: str = SHARED) -> str | None:
    """The agent's private value, else the shared one; the session's, else the project's."""
    for session in dict.fromkeys([session_id, PROJECT]):
        for owner in dict.fromkeys([agent_id, SHARED]):
            item = db.get(SessionMemoryModel, (session, owner, key))
            if item is not None:
                return item.value
    return None


def list_keys(db: Session, session_id: str, agent_id: str = SHARED) -> list[tuple[str, bool, bool]]:
    """(key, is_private, is_project) of the facts the agent can read: the
    session's and the project's, shared or its own."""
    rows = db.execute(
        select(SessionMemoryModel.key, SessionMemoryModel.agent_id, SessionMemoryModel.session_id)
        .where(
            SessionMemoryModel.session_id.in_([session_id, PROJECT]),
            SessionMemoryModel.agent_id.in_([agent_id, SHARED]),
        )
        .order_by(SessionMemoryModel.key)
    ).all()
    # Per key the fact retrieve_fact returns: the session's before the
    # project's, the agent's own before the shared one
    rank = {(session, owner): n for n, (session, owner) in enumerate(
        (s, o) for s in dict.fromkeys([session_id, PROJECT]) for o in dict.fromkeys([agent_id, SHARED])
    )}
    best: dict[str, tuple[int, bool, bool]] = {}
    for key, owner, session in rows:
        candidate = (rank[(session, owner)], owner != SHARED, session == PROJECT)
        if key not in best or candidate < best[key]:
            best[key] = candidate
    return [(key, private, project) for key, (_, private, project) in sorted(best.items())]


def delete_fact(db: Session, session_id: str, key: str, agent_id: str = SHARED) -> int:
    """Forgets a key the agent can read, in the session and the project; the number of facts removed."""
    removed = db.execute(
        delete(SessionMemoryModel).where(
            SessionMemoryModel.session_id.in_([session_id, PROJECT]),
            SessionMemoryModel.agent_id.in_([agent_id, SHARED]),
            SessionMemoryModel.key == key,
        )
    ).rowcount
    db.commit()
    return removed or 0
