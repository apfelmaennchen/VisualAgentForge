# backend/models/__init__.py
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""

    pass

from visual_agent_forge.backend.models.chat import SessionMessage, SessionTurn
from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.models.memory import SessionMemoryModel
from visual_agent_forge.backend.models.jobs import AgentJob

__all__ = ["Base", "SessionTurn", "SessionMessage", "AgentJob"]