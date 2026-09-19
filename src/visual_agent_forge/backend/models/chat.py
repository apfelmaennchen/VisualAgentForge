from datetime import datetime
from typing import List, Optional
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from visual_agent_forge.backend.models import Base


class SessionTurn(Base):
    """Represents a discrete interaction turn between user and agent."""

    __tablename__ = "session_turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Telemetry is stored exclusively on the turn level, isolated from chat history
    telemetry_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Ordered relationship to messages/steps belonging to this turn
    messages: Mapped[List["SessionMessage"]] = relationship(
        "SessionMessage",
        back_populates="turn",
        cascade="all, delete-orphan",
        order_by="SessionMessage.step_index",
    )


class SessionMessage(Base):
    """Stores sequential execution steps (user prompt, thoughts, tool outputs, final response)."""

    __tablename__ = "session_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    turn_id: Mapped[int] = mapped_column(ForeignKey("session_turns.id"), nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)  # 'user', 'assistant', 'system'
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    steps_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Sequencer steps array

    turn: Mapped[SessionTurn] = relationship("SessionTurn", back_populates="messages")