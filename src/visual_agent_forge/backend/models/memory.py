"""Facts agents remember per session (memory tools, services/memory_service.py)."""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from visual_agent_forge.backend.models import Base

# The owner of facts all agents of the session can read. An agent's own
# name as owner makes a fact private to it.
SHARED = "shared"


class SessionMemoryModel(Base):
    __tablename__ = "session_memories"

    session_id: Mapped[str] = mapped_column(String(255), primary_key=True, index=True)
    agent_id: Mapped[str] = mapped_column(String(255), primary_key=True, default=SHARED)
    key: Mapped[str] = mapped_column(String(255), primary_key=True)

    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
