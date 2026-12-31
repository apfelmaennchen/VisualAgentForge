"""
Visual Agent Forge - Dashboard Service
======================================
Builds the dashboard of one project from its database: flow runs and chat
jobs of the last days, what waits for a person (review steps, tool
approvals) and model usage per agent from the stored turn telemetry.

Runs started by the `vaf` CLI write to the same database, so they show up
here too. Synchronous; call it from a worker thread.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func

from visual_agent_forge.schemas.jobs import FINAL_JOB_STATUSES, JOB_STARTED
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.models.chat import SessionTurn
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.backend.models.jobs import AgentJob
from visual_agent_forge.backend.services.approval_service import PendingApproval
from visual_agent_forge.backend.services.job_slots import QueuedJob
from visual_agent_forge.schemas.dashboard import (
    JOB_STATUS_MAP,
    ActivityItem,
    CleanupRequest,
    CleanupResponse,
    DashboardCounts,
    DashboardResponse,
    ProjectStats,
    UsageRow,
    WaitingItem,
)
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunStatus

# Parsing a run's full state is the expensive part; older runs beyond this
# many are left out of the window.
MAX_RUNS = 500


def _utc(value: datetime | None) -> datetime | None:
    # SQLite hands back naive datetimes; they were stored as UTC
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _run_state(row: FlowRun) -> FlowRunState | None:
    try:
        return FlowRunState.model_validate_json(row.state_json)
    except ValidationError as exc:
        logger.warning(f"Dashboard: run {row.id} has an unreadable state: {exc}")
        return None


def _run_item(row: FlowRun) -> ActivityItem:
    status = row.status
    finished = None if status == "running" else _utc(row.updated_at)
    progress = None
    if row.total_steps:
        step = min(row.current_index + (0 if status == "completed" else 1), row.total_steps)
        progress = f"step {step} of {row.total_steps}"
    return ActivityItem(
        kind="flow_run",
        id=row.id,
        title=row.flow_id,
        session_id=row.session_id,
        status=status,
        started_at=_utc(row.created_at),
        finished_at=finished,
        progress=progress,
        error=row.error,
    )


def _job_item(job: AgentJob) -> ActivityItem:
    status = JOB_STATUS_MAP.get(job.status, "failed")
    return ActivityItem(
        kind="chat_job",
        id=job.id,
        title=job.agent_id,
        session_id=job.session_id,
        status=status,
        started_at=_utc(job.created_at),
        finished_at=None if status == "running" else _utc(job.updated_at),
        error=job.error_message,
    )


def _args_preview(args: dict[str, Any], width: int = 100) -> str:
    text = json.dumps(args, ensure_ascii=False, default=str)
    return text if len(text) <= width else text[: width - 1] + "…"


def _usage(turns: Iterable[SessionTurn]) -> list[UsageRow]:
    rows: dict[tuple[str, str], UsageRow] = {}
    for turn in turns:
        data: dict[str, Any] | None = turn.telemetry
        if not data or "phases" not in data:
            continue  # unfinished turns carry only their job's ids
        agent = data.get("agent_id") or "?"
        model = data.get("model") or "?"
        row = rows.setdefault((agent, model), UsageRow(agent_id=agent, model=model))
        phases = data.get("phases") or []
        row.turns += 1
        row.prompt_tokens += sum(int(p.get("prompt_tokens") or 0) for p in phases)
        row.output_tokens += sum(int(p.get("eval_tokens") or 0) for p in phases)
        row.wall_seconds += sum(float(p.get("wall_duration") or 0.0) for p in phases)
    return sorted(rows.values(), key=lambda r: (-r.turns, r.agent_id, r.model))


def build_dashboard(
    db_path: str | Path,
    pending_approvals: list[PendingApproval],
    days: int = 7,
    limit: int = 50,
    now: datetime | None = None,
    queued: Iterable[QueuedJob] = (),
) -> DashboardResponse:
    """`pending_approvals` are the process-wide waiting tool calls, `queued`
    the jobs waiting for a slot (not recorded yet); only those of this
    project are shown."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    # Compared against naive SQLite values as well
    since_naive = since.replace(tzinfo=None)

    db = get_session_by_path(db_path)
    try:
        run_rows = (
            db.query(FlowRun)
            .filter((FlowRun.created_at >= since_naive) | (FlowRun.status == "running")
                    | (FlowRun.status == "awaiting_input"))
            .order_by(FlowRun.created_at.desc())
            .limit(MAX_RUNS)
            .all()
        )
        job_rows = (
            db.query(AgentJob)
            .filter((AgentJob.created_at >= since_naive) | (AgentJob.status == JOB_STARTED))
            .order_by(AgentJob.created_at.desc())
            .all()
        )
        approval_job_ids = {p.job_id for p in pending_approvals}
        known_jobs = {
            job.id: job
            for job in db.query(AgentJob).filter(AgentJob.id.in_(approval_job_ids)).all()
        } if approval_job_ids else {}
        turns = db.query(SessionTurn).filter(SessionTurn.created_at >= since_naive).all()
    finally:
        db.close()

    # The agent steps of a flow run are jobs too; they belong to their run
    states = {row.id: _run_state(row) for row in run_rows}
    job_run: dict[str, FlowRun] = {}
    for row in run_rows:
        state = states[row.id]
        for step in state.steps.values() if state else ():
            if step.job_id:
                job_run[step.job_id] = row

    activity = [_run_item(row) for row in run_rows]
    # Sub-agents ('<session>/sub_…') and loop iterations ('<session>/<loop>_<i>')
    # are part of the job or run that started them.
    activity += [
        _job_item(job) for job in job_rows if job.id not in job_run and "/" not in job.session_id
    ]
    activity += [
        ActivityItem(kind="chat_job", id=job.job_id, title=job.agent_id,
                     session_id=job.session_id, status="queued", started_at=job.since)
        for job in queued
        if Path(job.db_path) == Path(db_path) and job.job_id not in job_run and "/" not in job.session_id
    ]
    activity.sort(key=lambda item: item.started_at, reverse=True)

    waiting: list[WaitingItem] = []
    for row in run_rows:
        state = states[row.id]
        if row.status != "awaiting_input" or state is None:
            continue
        for path, step in state.steps.items():
            # The review itself: a condition or loop around it waits too
            # and was listed as a second review
            if step.status == StepRunStatus.AWAITING_INPUT and step.step_type == "hitl":
                waiting.append(WaitingItem(
                    kind="review",
                    title=row.flow_id,
                    detail=step.name or path,
                    session_id=row.session_id,
                    execution_id=row.id,
                    flow_id=row.flow_id,
                    since=step.started_at or _utc(row.updated_at),
                ))
    for approval in pending_approvals:
        job = known_jobs.get(approval.job_id)
        if job is None:
            continue  # another project's job
        run = job_run.get(job.id)
        waiting.append(WaitingItem(
            kind="approval",
            title=run.flow_id if run else job.agent_id,
            detail=approval.tool,
            arguments=_args_preview(approval.args),
            session_id=run.session_id if run else job.session_id,
            execution_id=run.id if run else None,
            flow_id=run.flow_id if run else None,
            job_id=job.id,
            approval_id=approval.approval_id,
            since=approval.created_at,
        ))

    counts = DashboardCounts(
        running=sum(1 for a in activity if a.status == "running"),
        queued=sum(1 for a in activity if a.status == "queued"),
        waiting=len(waiting),
        failed=sum(1 for a in activity if a.status == "failed"),
        completed=sum(1 for a in activity if a.status == "completed"),
    )
    return DashboardResponse(
        days=days,
        counts=counts,
        waiting=waiting,
        activity=activity[:limit],
        usage=_usage(turns),
    )



def _files(folder: str | Path, pattern: str = "*") -> list[Path]:
    root = Path(folder)
    if not root.is_dir():
        return []
    return [p for p in root.rglob(pattern) if p.is_file() and not p.name.startswith(".")]


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0  # e.g. a work file deleted while counting


def project_stats(project: ProjectContext) -> ProjectStats:
    """Definitions, knowledge index, sessions and disk use of a project."""
    skills = skill_loader.list_skills_in_project(Path(project.skills_dir))
    db = get_session_by_path(project.db_path)
    try:
        indexed = db.query(func.count(func.distinct(ChunkModel.file_path))).scalar() or 0
        chunks = db.query(func.count(ChunkModel.id)).scalar() or 0
        sessions = {
            session for (session,) in db.query(SessionTurn.session_id).distinct() if "/" not in session
        }
    finally:
        db.close()
    db_path = Path(project.db_path)
    # SQLite in WAL mode keeps recent writes next to the database file
    db_files = [db_path, db_path.with_name(db_path.name + "-wal")]
    return ProjectStats(
        name=project.name,
        slug=project.slug,
        path=str(project.path),
        agents=len(_files(project.agents_dir, "*.md")),
        tasks=len(_files(project.tasks_dir, "*.md")),
        flows=len(_files(project.flows_dir, "*.md")),
        skills=sum(1 for s in skills if not s.builtin),
        builtin_skills=sum(1 for s in skills if s.builtin),
        knowledge_files=len(_files(project.knowledge_dir)),
        indexed_files=indexed,
        chunks=chunks,
        sessions=len(sessions),
        db_bytes=sum(_size(p) for p in db_files if p.exists()),
        workbench_bytes=sum(_size(p) for p in _files(project.workbench_dir)),
    )


FINISHED_RUN_STATUSES = ("completed", "failed", "cancelled")
WAITING_RUN_STATUSES = ("awaiting_input", "paused")


def cleanup(
    db_path: str | Path,
    request: CleanupRequest,
    active_runs: Iterable[str] = (),
    now: datetime | None = None,
) -> CleanupResponse:
    """Deletes history rows only: flow runs and job records. `active_runs`
    are runs a worker of this process drives; they are kept whatever their
    stored status says."""
    cutoff = None
    if request.older_than_days:
        cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=request.older_than_days)).replace(tzinfo=None)
    result = CleanupResponse()
    db = get_session_by_path(db_path)
    try:
        if request.flow_runs or request.waiting_runs:
            statuses = (FINISHED_RUN_STATUSES if request.flow_runs else ()) + (
                WAITING_RUN_STATUSES if request.waiting_runs else ())
            query = db.query(FlowRun).filter(FlowRun.status.in_(statuses))
            if cutoff is not None:
                query = query.filter(FlowRun.updated_at < cutoff)
            active = set(active_runs)
            if active:
                query = query.filter(FlowRun.id.notin_(active))
            result.flow_runs = query.delete(synchronize_session=False)
        if request.chat_jobs:
            query = db.query(AgentJob).filter(AgentJob.status.in_(FINAL_JOB_STATUSES))
            if cutoff is not None:
                query = query.filter(AgentJob.updated_at < cutoff)
            result.chat_jobs = query.delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    logger.info(f"Cleanup: removed {result.flow_runs} flow run(s) and {result.chat_jobs} job(s).")
    return result
