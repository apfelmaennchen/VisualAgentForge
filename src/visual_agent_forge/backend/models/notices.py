"""
Visual Agent Forge - Database Model for Session Notices
=======================================================
Notes for a chat session from outside its turns, e.g. "the flow you
started has finished". The next turn in the session hands the undelivered
ones to the model (as system information before the user's prompt) and
shows them to the user; then they count as delivered.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from visual_agent_forge.backend.models import Base


class SessionNotice(Base):
    __tablename__ = "session_notices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    # What the note is about (e.g. a flow run's execution id): a newer note
    # on the same subject replaces an undelivered older one
    subject: Mapped[str] = mapped_column(String, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
