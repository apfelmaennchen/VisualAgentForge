"""
Visual Agent Forge - Session Manager
====================================
The sessions of a project at a glance (Dashboard › Sessions): how much each
holds, when it was last used, what it started with; archiving one keeps it
whole but takes it out of the session selectors. Deleting is
db_services.clear_session_history.

A session's sub-sessions ('<session>/sub_…' of sub-agents, '<session>/items_0'
of loop iterations) belong to it: counted in, and listed under it (which
agent, what it was asked), so what a sub-agent did stays open to audit.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from visual_agent_forge.backend.models import AgentJob, SessionArchive, SessionMessage, SessionTurn
from visual_agent_forge.schemas.jobs import JOB_STARTED
from visual_agent_forge.schemas.sessions import SessionSummary, SubSession

PROMPT_CHARS = 160
# Sessions the Agents, Tasks and Skills views test in
TEST_PREFIXES = ("agent-", "task-", "skill-")


def top_level(session_id: str) -> str:
    return session_id.split("/", 1)[0]


def kind_of(session_id: str) -> str:
    if session_id.startswith("flow-"):
        return "flow"
    if session_id.startswith(TEST_PREFIXES):
        return "test"
    return "chat"


def archived_ids(db: Session) -> set[str]:
    return set(db.scalars(select(SessionArchive.session_id)).all())


def set_archived(db: Session, session_id: str, archived: bool) -> None:
    session_id = top_level(session_id)
    db.execute(delete(SessionArchive).where(SessionArchive.session_id == session_id))
    if archived:
        db.add(SessionArchive(session_id=session_id))
    db.commit()


def selectable_ids(db: Session) -> list[str]:
    """The sessions the Workbench and the flow view offer: top-level ones
    with turns, not archived."""
    hidden = archived_ids(db)
    ids = db.scalars(select(SessionTurn.session_id).distinct()).all()
    return sorted({top_level(s) for s in ids} - hidden)


def overview(db: Session, workbench_root: Path | None = None) -> list[SessionSummary]:
    """Every session with turns or a work folder, most recently used first."""
    summaries: dict[str, SessionSummary] = {}
    subs: dict[str, SubSession] = {}

    def summary(session_id: str) -> SessionSummary:
        if session_id not in summaries:
            summaries[session_id] = SessionSummary(session_id=session_id, kind=kind_of(session_id))
        return summaries[session_id]

    rows = db.execute(
        select(
            SessionTurn.session_id,
            func.count(SessionTurn.id),
            func.min(SessionTurn.created_at),
            func.max(SessionTurn.created_at),
        ).group_by(SessionTurn.session_id)
    ).all()
    for session_id, count, first, last in rows:
        item = summary(top_level(session_id))
        item.turns += count
        if session_id != item.session_id:
            item.sub_sessions += 1
            subs[session_id] = SubSession(session_id=session_id, turns=count, last_at=_utc(last))
            item.subs.append(subs[session_id])
        item.first_at = _earliest(item.first_at, _utc(first))
        item.last_at = _latest(item.last_at, _utc(last))

    # What each started with: the user message of its first turn
    # (a sub-session's: the task its caller gave)
    first_turns = select(func.min(SessionTurn.id)).group_by(SessionTurn.session_id)
    for session_id, content in db.execute(
        select(SessionTurn.session_id, SessionMessage.content)
        .join(SessionMessage, SessionMessage.turn_id == SessionTurn.id)
        .where(SessionTurn.id.in_(first_turns), SessionMessage.role == "user")
    ).all():
        text = " ".join(str(content or "").split())
        text = text if len(text) <= PROMPT_CHARS else text[: PROMPT_CHARS - 1] + "…"
        if session_id in subs:
            subs[session_id].first_prompt = text
        else:
            summary(session_id).first_prompt = text

    # Which agent each sub-session ran (its first job)
    for session_id, agent_id in db.execute(
        select(AgentJob.session_id, AgentJob.agent_id).where(AgentJob.session_id.like("%/%"))
        .order_by(AgentJob.created_at.desc())
    ).all():
        if session_id in subs and agent_id:
            subs[session_id].agent_id = agent_id

    running = db.scalars(select(AgentJob.session_id).where(AgentJob.status == JOB_STARTED)).all()
    for session_id in running:
        summary(top_level(session_id)).running = True

    for session_id in archived_ids(db):
        summary(session_id).archived = True

    if workbench_root and Path(workbench_root).is_dir():
        for folder in Path(workbench_root).iterdir():
            if folder.is_dir() and not folder.name.startswith("."):
                item = summary(folder.name)
                files = [p for p in folder.rglob("*") if p.is_file()]
                item.files = len(files)
                item.bytes = sum(_size(p) for p in files)
                if item.last_at is None and files:
                    item.last_at = datetime.fromtimestamp(max(p.stat().st_mtime for p in files), timezone.utc)

    for item in summaries.values():
        item.subs.sort(key=lambda s: (s.last_at or datetime.min.replace(tzinfo=timezone.utc), s.session_id))
    return sorted(
        summaries.values(),
        key=lambda s: s.last_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )


def _utc(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _earliest(a: datetime | None, b: datetime | None) -> datetime | None:
    return min(x for x in (a, b) if x) if (a or b) else None


def _latest(a: datetime | None, b: datetime | None) -> datetime | None:
    return max(x for x in (a, b) if x) if (a or b) else None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0
