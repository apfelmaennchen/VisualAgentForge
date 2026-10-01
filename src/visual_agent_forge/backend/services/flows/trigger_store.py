"""
Visual Agent Forge - Trigger State and Fire Log
===============================================
Reads and writes `trigger_states` and `trigger_fires` of a project
database. Call from worker threads (asyncio.to_thread), never directly on
the event loop.

SQLite keeps no time zone: times are stored as UTC and read back as UTC.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.triggers import TriggerFire, TriggerSeen, TriggerState
from visual_agent_forge.schemas.triggers import TriggerFireInfo

# Fires kept per trigger; older ones are removed when a new one is recorded
KEEP_FIRES = 100


@dataclass
class StateRecord:
    enabled: bool = False
    enabled_at: datetime | None = None
    last_planned: datetime | None = None
    cursor: str | None = None
    token: str | None = None


def _store(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _read(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def states(db_path: str | Path, flow_id: str | None = None) -> dict[tuple[str, str], StateRecord]:
    """(flow_id, trigger_id) → state; triggers never switched on are missing."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(TriggerState)
        if flow_id is not None:
            query = query.filter(TriggerState.flow_id == flow_id)
        return {
            (row.flow_id, row.trigger_id): StateRecord(row.enabled, _read(row.enabled_at), _read(row.last_planned),
                                                       row.cursor, row.token)
            for row in query.all()
        }
    finally:
        db.close()


def set_enabled(db_path: str | Path, flow_id: str, trigger_id: str, enabled: bool, now: datetime) -> StateRecord:
    """Switching on starts counting now: nothing before it is caught up."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(TriggerState, (flow_id, trigger_id))
        if row is None:
            row = TriggerState(flow_id=flow_id, trigger_id=trigger_id)
            db.add(row)
        if enabled and not row.enabled:
            row.enabled_at = _store(now)
            row.last_planned = _store(now)
        row.enabled = enabled
        row.updated_at = _store(now)
        db.commit()
        return StateRecord(row.enabled, _read(row.enabled_at), _read(row.last_planned), row.cursor, row.token)
    finally:
        db.close()


def set_cursor(db_path: str | Path, flow_id: str, trigger_id: str, cursor: str) -> None:
    """How far a mail trigger has read (the state row is created if needed)."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(TriggerState, (flow_id, trigger_id))
        if row is None:
            row = TriggerState(flow_id=flow_id, trigger_id=trigger_id, enabled=False)
            db.add(row)
        row.cursor = cursor
        db.commit()
    finally:
        db.close()


def claim(db_path: str | Path, flow_id: str, trigger_id: str, planned: datetime, manual: bool = False,
          subject: str | None = None) -> int | None:
    """Records the fire of a slot; None when another process already did
    (the unique fire key). Moves the trigger's last planned time on."""
    db = get_session_by_path(db_path)
    try:
        fire = TriggerFire(flow_id=flow_id, trigger_id=trigger_id, planned_at=_store(planned),
                           fired_at=_store(datetime.now(timezone.utc)), manual=manual, pid=os.getpid(),
                           subject=subject)
        db.add(fire)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            _advance(db, flow_id, trigger_id, planned, manual)
            db.commit()
            return None
        _advance(db, flow_id, trigger_id, planned, manual)
        _prune(db, flow_id, trigger_id)
        db.commit()
        return fire.id
    finally:
        db.close()


def _advance(db, flow_id: str, trigger_id: str, planned: datetime, manual: bool) -> None:
    if manual:
        return  # a test fire does not move the schedule
    row = db.get(TriggerState, (flow_id, trigger_id))
    if row is not None and (row.last_planned is None or _read(row.last_planned) < planned):
        row.last_planned = _store(planned)


def _prune(db, flow_id: str, trigger_id: str) -> None:
    old = (
        db.query(TriggerFire.id)
        .filter(TriggerFire.flow_id == flow_id, TriggerFire.trigger_id == trigger_id)
        .order_by(TriggerFire.fired_at.desc(), TriggerFire.id.desc())
        .offset(KEEP_FIRES)
        .all()
    )
    if old:
        db.query(TriggerFire).filter(TriggerFire.id.in_([row.id for row in old])).delete(synchronize_session=False)


def finish(db_path: str | Path, fire_id: int, outcome: str, reason: str | None = None,
           execution_id: str | None = None) -> None:
    db = get_session_by_path(db_path)
    try:
        row = db.get(TriggerFire, fire_id)
        if row is not None:
            row.outcome, row.reason, row.execution_id = outcome, reason, execution_id
            db.commit()
    finally:
        db.close()


def last_started(db_path: str | Path, flow_id: str, trigger_id: str) -> str | None:
    """The execution id of the trigger's latest started run."""
    db = get_session_by_path(db_path)
    try:
        row = (
            db.query(TriggerFire)
            .filter(TriggerFire.flow_id == flow_id, TriggerFire.trigger_id == trigger_id,
                    TriggerFire.outcome == "started")
            .order_by(TriggerFire.fired_at.desc(), TriggerFire.id.desc())
            .first()
        )
        return row.execution_id if row else None
    finally:
        db.close()


def recent(db_path: str | Path, flow_id: str, limit: int = 5) -> dict[str, list[TriggerFireInfo]]:
    """trigger_id → its latest fires, newest first."""
    db = get_session_by_path(db_path)
    try:
        rows = (
            db.query(TriggerFire)
            .filter(TriggerFire.flow_id == flow_id)
            .order_by(TriggerFire.fired_at.desc(), TriggerFire.id.desc())
            .all()
        )
    finally:
        db.close()
    result: dict[str, list[TriggerFireInfo]] = {}
    for row in rows:
        fires = result.setdefault(row.trigger_id, [])
        if len(fires) < limit:
            fires.append(TriggerFireInfo(
                planned_at=_read(row.planned_at), fired_at=_read(row.fired_at), manual=row.manual,
                outcome=row.outcome, reason=row.reason, execution_id=row.execution_id,
                subject=row.subject,
            ))
    return result


# --- folder triggers: files seen ---------------------------------------------------------------


def unseen(db_path: str | Path, flow_id: str, trigger_id: str, keys: list[str]) -> set[str]:
    """The keys (files) among `keys` the trigger has not handled yet."""
    if not keys:
        return set()
    db = get_session_by_path(db_path)
    try:
        seen = {
            row.key for row in db.query(TriggerSeen.key).filter(
                TriggerSeen.flow_id == flow_id, TriggerSeen.trigger_id == trigger_id, TriggerSeen.key.in_(keys))
        }
        return set(keys) - seen
    finally:
        db.close()


def claim_file(db_path: str | Path, flow_id: str, trigger_id: str, key: str) -> bool:
    """Marks a file handled; False when another process already did."""
    db = get_session_by_path(db_path)
    try:
        db.add(TriggerSeen(flow_id=flow_id, trigger_id=trigger_id, key=key,
                           seen_at=_store(datetime.now(timezone.utc))))
        try:
            db.commit()
            return True
        except IntegrityError:
            db.rollback()
            return False
    finally:
        db.close()


def mark_seen(db_path: str | Path, flow_id: str, trigger_id: str, keys: list[str]) -> None:
    """The files already there when the trigger was switched on: not new."""
    for key in unseen(db_path, flow_id, trigger_id, keys):
        claim_file(db_path, flow_id, trigger_id, key)


def forget_gone(db_path: str | Path, flow_id: str, trigger_id: str, present: list[str],
                older_than: datetime) -> int:
    """Removes seen files that are no longer in the folder (moved or
    deleted), so the table does not grow forever; recent ones stay."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(TriggerSeen).filter(
            TriggerSeen.flow_id == flow_id, TriggerSeen.trigger_id == trigger_id,
            TriggerSeen.seen_at < _store(older_than))
        if present:
            query = query.filter(TriggerSeen.key.notin_(present))
        count = query.delete(synchronize_session=False)
        db.commit()
        return count
    finally:
        db.close()


# --- watch triggers ------------------------------------------------------------------------------


def swap_cursor(db_path: str | Path, flow_id: str, trigger_id: str, old: str | None, new: str) -> bool:
    """Sets the cursor to `new` if it still is `old`: the process whose
    update succeeds handles the change, every other one skips it."""
    db = get_session_by_path(db_path)
    try:
        query = db.query(TriggerState).filter(TriggerState.flow_id == flow_id,
                                              TriggerState.trigger_id == trigger_id)
        query = query.filter(TriggerState.cursor.is_(None) if old is None else TriggerState.cursor == old)
        changed = query.update({TriggerState.cursor: new}, synchronize_session=False)
        db.commit()
        return changed == 1
    finally:
        db.close()


def forget_keys(db_path: str | Path, flow_id: str, trigger_id: str, keys: list[str]) -> None:
    """Events whose condition is false again: they may fire again later."""
    if not keys:
        return
    db = get_session_by_path(db_path)
    try:
        db.query(TriggerSeen).filter(TriggerSeen.flow_id == flow_id, TriggerSeen.trigger_id == trigger_id,
                                     TriggerSeen.key.in_(keys)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def reset(db_path: str | Path, flow_id: str, trigger_id: str) -> None:
    """Switched on again: no cursor, nothing seen (a new baseline)."""
    db = get_session_by_path(db_path)
    try:
        db.query(TriggerSeen).filter(TriggerSeen.flow_id == flow_id,
                                     TriggerSeen.trigger_id == trigger_id).delete(synchronize_session=False)
        row = db.get(TriggerState, (flow_id, trigger_id))
        if row is not None:
            row.cursor = None
        db.commit()
    finally:
        db.close()


# --- webhook triggers ----------------------------------------------------------------------------


def set_token(db_path: str | Path, flow_id: str, trigger_id: str, token: str) -> None:
    """A webhook trigger's secret (the state row is created if needed)."""
    db = get_session_by_path(db_path)
    try:
        row = db.get(TriggerState, (flow_id, trigger_id))
        if row is None:
            row = TriggerState(flow_id=flow_id, trigger_id=trigger_id, enabled=False)
            db.add(row)
        row.token = token
        db.commit()
    finally:
        db.close()
