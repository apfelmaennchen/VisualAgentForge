"""
Visual Agent Forge - Trigger Service
====================================
Starts flows by their `triggers:` while the server runs: a task per
switched-on trigger sleeps until its next planned time and fires it. The
flow files are the source: they are scanned on start and every
RESCAN_SECONDS, and a changed file rebuilds its project's triggers.

A fire claims its slot in the project DB first (trigger_store.claim): only
one process starts a run per slot, even with a second VAF server or a
`vaf` process on the same project. A run of the same trigger that is still
going (running, paused, waiting for a review) makes the next fire a skip.

Missed slots (VAF was not running, the computer slept): with `catch_up:
last` the latest one fires when VAF runs again, with `none` it is recorded
as skipped.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from visual_agent_forge.backend.core import project_loader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_schedule, trigger_store
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import (
    FlowCheckFailed,
    flow_run_manager,
)
from visual_agent_forge.schemas.flow_runs import FlowRunRequest, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowTrigger
from visual_agent_forge.schemas.triggers import ScheduledFire, TriggerFireInfo, TriggerInfo

RESCAN_SECONDS = 30
# A slot fired this late counts as missed (catch_up decides); below it the
# loop was merely busy
LATE = timedelta(minutes=2)
# Longest single sleep: the wall clock is checked again after it, so a
# computer that slept or a changed clock does not shift the schedule
MAX_SLEEP_SECONDS = 60
BUSY = (FlowRunStatus.RUNNING, FlowRunStatus.PAUSED, FlowRunStatus.AWAITING_INPUT)

Key = tuple[str, str, str]  # project id, flow id, trigger id


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class TriggerNotFound(Exception):
    pass


@dataclass
class _ProjectTriggers:
    project: ProjectContext
    signature: tuple
    flows: dict[str, list[FlowTrigger]]  # flow id → its triggers
    switched_on: frozenset = frozenset()  # (flow id, trigger id) switched on when loaded


def scan_flows(project: ProjectContext) -> tuple[tuple, dict[str, list[FlowTrigger]] | None]:
    """The flow files' signature (see scan_signature) and the triggers per
    flow, parsed; flows without triggers are left out."""
    signature = scan_signature(project)
    loader = FlowLoaderService()
    flows = {info.id: info.config.triggers for info in loader.list_flow_infos(Path(project.path))
             if info.config.triggers}
    return signature, flows


def scan_signature(project: ProjectContext) -> tuple:
    """Names, times and sizes of the flow files: cheap to compare every
    RESCAN_SECONDS, the files are only parsed when it changes."""
    flows_dir = Path(project.flows_dir)
    if not flows_dir.is_dir():
        return ()
    entries = []
    for path in sorted(flows_dir.rglob("*.md")):
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((str(path), stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


async def sleep_until(target: datetime) -> None:
    while (remaining := (target - now_utc()).total_seconds()) > 0:
        await asyncio.sleep(min(remaining, MAX_SLEEP_SECONDS))


class TriggerService:
    """The triggers of all registered projects in this server process
    (module instance `trigger_service`)."""

    def __init__(self) -> None:
        self._projects: dict[str, _ProjectTriggers] = {}
        self._tasks: dict[Key, asyncio.Task] = {}
        self._next: dict[Key, datetime] = {}
        self._supervisor: asyncio.Task | None = None

    # --- lifecycle --------------------------------------------------------------

    async def start(self) -> None:
        if self._supervisor is None:
            self._supervisor = asyncio.create_task(self._supervise(), name="vaf-triggers")

    async def stop(self) -> None:
        tasks = list(self._tasks.values()) + ([self._supervisor] if self._supervisor else [])
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._next.clear()
        self._projects.clear()
        self._supervisor = None

    async def _supervise(self) -> None:
        while True:
            try:
                await self.rescan()
            except Exception as err:
                logger.error(f"Triggers: scanning the projects failed: {err}", exc_info=True)
            await asyncio.sleep(RESCAN_SECONDS)

    async def rescan(self) -> None:
        """Rebuilds the triggers of projects whose flow files changed."""
        records = await asyncio.to_thread(project_loader.registered_projects)
        seen = set()
        for record in records:
            project = project_loader.context_of(record)
            seen.add(project.id)
            known = self._projects.get(project.id)
            signature = await asyncio.to_thread(scan_signature, project)
            if known is not None and known.signature == signature:
                # Switched on or off elsewhere (`vaf triggers on`, another server)?
                if not known.flows or await self._switched_on(project) == known.switched_on:
                    continue
            await self.reload(project)
        for project_id in set(self._projects) - seen:  # removed from the registry
            self._cancel(project_id)
            del self._projects[project_id]

    async def reload(self, project: ProjectContext) -> None:
        """Reads the project's flow files and trigger states again and
        restarts its trigger tasks."""
        signature, flows = await asyncio.to_thread(scan_flows, project)
        self._cancel(project.id)
        self._projects[project.id] = _ProjectTriggers(project, signature, flows or {})
        if not flows:
            return  # no triggers: the project DB is not even opened
        states = await asyncio.to_thread(trigger_store.states, project.db_path)
        self._projects[project.id].switched_on = frozenset(key for key, state in states.items() if state.enabled)
        for flow_id, triggers in flows.items():
            for trigger in triggers:
                state = states.get((flow_id, trigger.id))
                if state is None or not state.enabled:
                    continue
                key = (project.id, flow_id, trigger.id)
                self._tasks[key] = asyncio.create_task(
                    self._run(key, project, flow_id, trigger, state), name=f"vaf-trigger-{flow_id}-{trigger.id}"
                )

    async def _switched_on(self, project: ProjectContext) -> frozenset:
        states = await asyncio.to_thread(trigger_store.states, project.db_path)
        return frozenset(key for key, state in states.items() if state.enabled)

    def _cancel(self, project_id: str) -> None:
        for key in [k for k in self._tasks if k[0] == project_id]:
            self._tasks.pop(key).cancel()
            self._next.pop(key, None)

    # --- the schedule -------------------------------------------------------------

    async def _run(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                   state: trigger_store.StateRecord) -> None:
        start = now_utc()
        try:
            schedule = trigger_schedule.make(trigger, anchor=state.enabled_at or start)
        except ValueError as err:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
            return
        last = state.last_planned or state.enabled_at or start
        while True:
            now = now_utc()
            due = trigger_schedule.latest_missed(schedule, last, now)
            if due is not None:
                self._next.pop(key, None)
                try:
                    if now - due > LATE and trigger.catch_up == "none":
                        await self.record_skip(project, flow_id, trigger, due,
                                               "Missed while VAF was not running (catch_up: none).")
                    else:
                        await self.fire(project, flow_id, trigger, due)
                except Exception as err:  # the schedule goes on
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' failed to fire: {err}", exc_info=True)
                last = due
                continue
            upcoming = trigger_schedule.next_after(schedule, max(last, now))
            if upcoming is None:
                return
            self._next[key] = upcoming
            await sleep_until(upcoming)

    # --- firing -------------------------------------------------------------------

    async def fire(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                   planned: datetime, manual: bool = False) -> TriggerFireInfo | None:
        """Starts the flow for this slot; None if another process took it."""
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual)
        if fire_id is None:
            logger.info(f"Trigger '{trigger.id}' of flow '{flow_id}': slot {planned:%Y-%m-%d %H:%M} "
                        "was fired by another process.")
            return None
        outcome, reason, execution_id = "started", None, None
        busy = await self._busy(project, flow_id, trigger)
        if busy:
            outcome, reason = "skipped", busy
        else:
            try:
                run = await flow_run_manager.start(project, flow_id, FlowRunRequest(
                    session_id=trigger.session, inputs=dict(trigger.inputs)))
                execution_id = run.execution_id
            except FlowCheckFailed as err:
                outcome, reason = "failed", "Flow check: " + "; ".join(p.message for p in err.problems)
            except Exception as err:
                outcome, reason = "failed", str(err) or type(err).__name__
        await asyncio.to_thread(trigger_store.finish, project.db_path, fire_id, outcome, reason, execution_id)
        how = "by hand" if manual else f"for {planned.astimezone(trigger_schedule.local_zone()):%Y-%m-%d %H:%M}"
        if outcome == "started":
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' {how} (run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' {how}: {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id)

    async def record_skip(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                          planned: datetime, reason: str) -> None:
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned)
        if fire_id is not None:
            await asyncio.to_thread(trigger_store.finish, project.db_path, fire_id, "skipped", reason)
            logger.info(f"Trigger '{trigger.id}' of flow '{flow_id}': {reason}")

    async def _busy(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> str | None:
        """Why the trigger's previous run blocks a new one, or None."""
        execution_id = await asyncio.to_thread(trigger_store.last_started, project.db_path, flow_id, trigger.id)
        if not execution_id:
            return None
        run = await asyncio.to_thread(repo.load_run, project.db_path, execution_id)
        if run is None or run.status not in BUSY:
            return None
        status = "waiting for a review" if run.status is FlowRunStatus.AWAITING_INPUT else run.status.value
        return f"The previous run ({execution_id[:8]}) is still {status}."

    # --- for the API ----------------------------------------------------------------

    async def list(self, project: ProjectContext, flow_id: str) -> list[TriggerInfo]:
        triggers = await self._triggers_of(project, flow_id)
        if not triggers:
            return []
        states, fires = await asyncio.gather(
            asyncio.to_thread(trigger_store.states, project.db_path, flow_id),
            asyncio.to_thread(trigger_store.recent, project.db_path, flow_id),
        )
        now = now_utc()
        result = []
        for trigger in triggers:
            state = states.get((flow_id, trigger.id)) or trigger_store.StateRecord()
            info = TriggerInfo(
                flow_id=flow_id, id=trigger.id, kind=trigger.kind, spec=trigger.spec,
                inputs=trigger.inputs, session=trigger.session, catch_up=trigger.catch_up,
                enabled=state.enabled, recent=fires.get(trigger.id, []),
            )
            try:
                schedule = trigger_schedule.make(trigger, anchor=state.enabled_at or now)
                if state.enabled:
                    info.next_fire = self._next.get((project.id, flow_id, trigger.id)) or \
                        trigger_schedule.next_after(schedule, max(state.last_planned or now, now))
            except ValueError as err:
                info.problem = str(err)
            result.append(info)
        return result

    async def set_enabled(self, project: ProjectContext, flow_id: str, trigger_id: str,
                          enabled: bool) -> TriggerInfo:
        await self._find(project, flow_id, trigger_id)
        await asyncio.to_thread(trigger_store.set_enabled, project.db_path, flow_id, trigger_id, enabled, now_utc())
        logger.info(f"Trigger '{trigger_id}' of flow '{flow_id}' switched {'on' if enabled else 'off'} ({project.slug}).")
        await self.reload(project)
        return next(info for info in await self.list(project, flow_id) if info.id == trigger_id)

    async def fire_now(self, project: ProjectContext, flow_id: str, trigger_id: str) -> TriggerFireInfo:
        """A test fire: the trigger's inputs and session, now, whether it is
        switched on or not; its schedule is not moved."""
        trigger = await self._find(project, flow_id, trigger_id)
        planned = now_utc()
        # Its slot is the moment of the click; should the schedule have taken
        # exactly that one, the next microsecond is free
        while (info := await self.fire(project, flow_id, trigger, planned, manual=True)) is None:
            planned += timedelta(microseconds=1)
        return info

    def next_fires(self, project: ProjectContext) -> list[ScheduledFire]:
        return sorted(
            (ScheduledFire(flow_id=flow_id, trigger_id=trigger_id, next_fire=when)
             for (project_id, flow_id, trigger_id), when in self._next.items() if project_id == project.id),
            key=lambda fire: fire.next_fire,
        )

    async def _triggers_of(self, project: ProjectContext, flow_id: str) -> list[FlowTrigger]:
        loader = FlowLoaderService()
        info = await asyncio.to_thread(loader.get_flow_info, flow_id, Path(project.path))
        return info.config.triggers

    async def _find(self, project: ProjectContext, flow_id: str, trigger_id: str) -> FlowTrigger:
        for trigger in await self._triggers_of(project, flow_id):
            if trigger.id == trigger_id:
                return trigger
        raise TriggerNotFound(f"Flow '{flow_id}' has no trigger '{trigger_id}'.")


trigger_service = TriggerService()
