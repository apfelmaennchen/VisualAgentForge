"""
Visual Agent Forge - Database Models for Chat Sessions and Telemetry
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from visual_agent_forge.backend.models import Base


class SessionTurn(Base):
    """Represents a discrete interaction turn between user and agent."""

    __tablename__ = "session_turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Telemetry stored exclusively on the turn level (AgentTurnTelemetry serialized as JSON)
    telemetry_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Ordered relationship to messages/steps belonging to this turn
    messages: Mapped[list[SessionMessage]] = relationship(
        "SessionMessage",
        back_populates="turn",
        cascade="all, delete-orphan",
        order_by="SessionMessage.step_index",
    )

    @property
    def telemetry(self) -> dict[str, Any] | None:
        """Helper property to parse stored JSON telemetry into a dictionary."""
        if self.telemetry_json:
            try:
                return json.loads(self.telemetry_json)
            except json.JSONDecodeError:
                return None
        return None

    @telemetry.setter
    def telemetry(self, value: dict[str, Any] | Any | None) -> None:
        """Helper setter to accept dicts or Pydantic models (like AgentTurnTelemetry)."""
        if value is None:
            self.telemetry_json = None
        elif hasattr(value, "model_dump_json"):
            self.telemetry_json = value.model_dump_json(exclude_none=True)
        elif isinstance(value, dict):
            self.telemetry_json = json.dumps(value)
        elif isinstance(value, str):
            self.telemetry_json = value


class SessionMessage(Base):
    """Stores sequential execution steps (user prompt, thoughts, tool outputs, final response)."""

    __tablename__ = "session_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    turn_id: Mapped[int] = mapped_column(
        ForeignKey("session_turns.id", ondelete="CASCADE"), nullable=False
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(
        String, nullable=False
    )  # 'user', 'assistant', 'system'
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    steps_json: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )  # StreamSequencer steps array
    # running while the job works (its steps are saved as they happen), then
    # completed, cancelled, error, or interrupted (the process ended mid-turn)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="completed", server_default="completed"
    )

    turn: Mapped[SessionTurn] = relationship("SessionTurn", back_populates="messages")

class SessionArchive(Base):
    """A session put aside: kept whole (history, files, searchable by the
    session_history tools), but left out of the session selectors."""

    __tablename__ = "session_archive"

    session_id: Mapped[str] = mapped_column(String, primary_key=True)
    archived_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
