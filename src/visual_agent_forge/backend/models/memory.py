# backend/models/memory_service.py
from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from visual_agent_forge.backend.models import Base


class SessionMemoryModel(Base):
    """Session-scoped (and optionally agent-scoped) key-value store."""

    __tablename__ = "session_memories"

    session_id: Mapped[str] = mapped_column(String(255), primary_key=True, index=True)
    # agent_id als Teil des Composite Primary Key, Standard: "shared"
    agent_id: Mapped[str] = mapped_column(String(255), primary_key=True, default="shared")
    key: Mapped[str] = mapped_column(String(255), primary_key=True)

    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )