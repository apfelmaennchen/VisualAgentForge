# backend/core/memory_service.py
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models.memory import SessionMemoryModel


class MemoryService:
    def __init__(self, db_session: Session):
        self.db = db_session

    def store_fact(self, session_id: str, key: str, value: str, agent_id: str = "shared") -> None:
        stmt = select(SessionMemoryModel).where(
            SessionMemoryModel.session_id == session_id,
            SessionMemoryModel.agent_id == agent_id,
            SessionMemoryModel.key == key,
        )
        memory_item = self.db.execute(stmt).scalar_one_or_none()

        if memory_item:
            memory_item.value = value
        else:
            memory_item = SessionMemoryModel(
                session_id=session_id,
                agent_id=agent_id,
                key=key,
                value=value,
            )
            self.db.add(memory_item)

        self.db.commit()

    def retrieve_fact(self, session_id: str, key: str, agent_id: str = "shared") -> Optional[str]:
        # 1. Versuche zuerst den agenten-spezifischen Eintrag zu lesen
        if agent_id != "shared":
            stmt = select(SessionMemoryModel.value).where(
                SessionMemoryModel.session_id == session_id,
                SessionMemoryModel.agent_id == agent_id,
                SessionMemoryModel.key == key,
            )
            val = self.db.execute(stmt).scalar_one_or_none()
            if val is not None:
                return val

        # 2. Fallback auf shared memory
        stmt_shared = select(SessionMemoryModel.value).where(
            SessionMemoryModel.session_id == session_id,
            SessionMemoryModel.agent_id == "shared",
            SessionMemoryModel.key == key,
        )
        return self.db.execute(stmt_shared).scalar_one_or_none()

    def list_keys(self, session_id: str, agent_id: str = "shared") -> List[str]:
        """Sammelt sowohl shared Keys als auch private Agenten-Keys."""
        stmt = select(SessionMemoryModel.key).where(
            SessionMemoryModel.session_id == session_id,
            SessionMemoryModel.agent_id.in_([agent_id, "shared"]),
        ).distinct().order_by(SessionMemoryModel.key)

        return list(self.db.execute(stmt).scalars().all())