# backend/models/__init__.py
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""

    pass

from visual_agent_forge.backend.models.chat import SessionArchive, SessionMessage, SessionTurn
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.models.memory import SessionMemoryModel
from visual_agent_forge.backend.models.jobs import AgentJob
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.backend.models.audit import ToolCallLog
from visual_agent_forge.backend.models.notices import SessionNotice
from visual_agent_forge.backend.models.triggers import TriggerFire, TriggerSeen, TriggerState

__all__ = ["Base", "SessionArchive", "SessionTurn", "SessionMessage", "AgentJob", "FlowRun", "ToolCallLog", "SessionNotice", "TriggerState", "TriggerFire", "TriggerSeen"]