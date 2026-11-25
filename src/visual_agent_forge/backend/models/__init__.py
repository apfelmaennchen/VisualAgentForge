# backend/models/__init__.py
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""

    pass


# The models import Base, so they come after it; importing them here
# registers every table with Base.metadata
from visual_agent_forge.backend.models.chat import SessionArchive, SessionMessage, SessionTurn
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.models.memory import SessionMemoryModel
from visual_agent_forge.backend.models.jobs import AgentJob
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.backend.models.audit import ToolCallLog
from visual_agent_forge.backend.models.notices import SessionNotice
from visual_agent_forge.backend.models.triggers import TriggerFire, TriggerSeen, TriggerState

__all__ = [
    "AgentJob", "Base", "ChunkModel", "FlowRun", "KnowledgeFile", "SessionArchive", "SessionMemoryModel",
    "SessionMessage", "SessionNotice", "SessionTurn", "ToolCallLog", "TriggerFire", "TriggerSeen", "TriggerState",
]