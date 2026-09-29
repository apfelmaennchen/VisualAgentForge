"""
Visual Agent Forge - Session Notices
====================================
Notes for a chat session from outside its turns (see models/notices.py):
`add` from wherever something happens (a flow run stopped), `take` when
the session's next turn starts.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.notices import SessionNotice


def add(db_path: str | Path, session_id: str, subject: str, text: str) -> None:
    """Stores a note; an undelivered older one on the same subject goes
    (e.g. "waits for your review", then "completed": only the news counts).
    Blocking: call it in a worker thread."""
    db = get_session_by_path(db_path)
    try:
        db.query(SessionNotice).filter(
            SessionNotice.session_id == session_id,
            SessionNotice.subject == subject,
            SessionNotice.delivered.is_(False),
        ).delete()
        db.add(SessionNotice(session_id=session_id, subject=subject, text=text))
        db.commit()
    finally:
        db.close()


def take(db: Session, session_id: str) -> list[str]:
    """The undelivered notes of a session, oldest first, now marked as
    delivered (committed with the caller's next commit)."""
    notices = (
        db.query(SessionNotice)
        .filter(SessionNotice.session_id == session_id, SessionNotice.delivered.is_(False))
        .order_by(SessionNotice.id)
        .all()
    )
    for notice in notices:
        notice.delivered = True
    return [notice.text for notice in notices]


def as_system_info(texts: list[str]) -> str:
    """How the notes precede the user's prompt in what the model gets."""
    lines = "\n".join(f"- {text}" for text in texts)
    return f"[System information, not written by the user]\n{lines}"
