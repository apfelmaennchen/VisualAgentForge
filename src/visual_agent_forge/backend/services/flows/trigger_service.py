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
For the triggers of a queue (folder, mail, watch, after, knowledge) a run
waiting for a review does not count: the next item runs up to its own
review instead of the model idling (unless the trigger has a fixed
session).

Missed slots (VAF was not running, the computer slept): with `catch_up:
last` the latest one fires when VAF runs again, with `none` it is recorded
as skipped.

A folder trigger looks into its folder every FOLDER_POLL_SECONDS instead
(trigger_folder.py): each new file starts a run with the file in its work
folder, one run after the other; the file itself is the fire key
(trigger_store.claim_file). Files already there when it is switched on are
not new; files that arrived while VAF was not running are.

A mail trigger looks into an IMAP folder every `poll` (trigger_mail.py):
each new mail starts a run with its fields and attachments, one after the
other; the trigger remembers the folder's last UID (its cursor), each mail
is claimed like a file.

A watch trigger calls a read-only tool every `watch.every` and fires on
what trigger_watch.evaluate finds: new items, a condition that became
true, a changed result. Events are claimed like files; a changed result
is claimed by swapping the cursor (its fingerprint).

An 'after' trigger looks every AFTER_POLL_SECONDS for runs of its source
flow that ended (in the project DB: runs of this server, of `vaf`, of
another server alike); each end is claimed once. A run remembers the chain
of flows whose end started it: a flow never starts itself, and a chain
stops after MAX_CHAIN flows (A after B after A, two error flows).

A knowledge trigger looks every KNOWLEDGE_POLL_SECONDS for documents of
its knowledge folder indexed since its cursor (trigger_knowledge.py); a
document is claimed by path, size and time, so a rebuild starts nothing.

A webhook trigger has no loop: its URL (trigger_webhook.py) is in the
token map while it is switched on, and each accepted request starts a run
(in parallel: a sender's events are not refused because one is busy).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.core import project_loader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.forge.tools.path_resolver import session_dir
from visual_agent_forge.backend.services.flows import (
    trigger_folder,
    trigger_knowledge,
    trigger_mail,
    trigger_schedule,
    trigger_store,
    trigger_watch,
    trigger_webhook,
)
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import (
    FlowCheckFailed,
    flow_run_manager,
)
from visual_agent_forge.schemas.flow_runs import FlowRunRequest, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowTrigger, every_seconds
from visual_agent_forge.backend.core import project_events
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.schemas.dashboard import ProjectEvent
from visual_agent_forge.schemas.triggers import TriggerEvent, TriggerFireInfo, TriggerInfo

RESCAN_SECONDS = 30
# A slot fired this late counts as missed (catch_up decides); below it the
# loop was merely busy
LATE = timedelta(minutes=2)
# Longest single sleep: the wall clock is checked again after it, so a
# computer that slept or a changed clock does not shift the schedule
MAX_SLEEP_SECONDS = 60
BUSY = (FlowRunStatus.RUNNING, FlowRunStatus.PAUSED, FlowRunStatus.AWAITING_INPUT)
# Triggers that fire for a point in time, not for an item of a queue
SLOT_KINDS = ("schedule", "every")
# How often a folder trigger looks into its folder
FOLDER_POLL_SECONDS = 5
# How often an 'after' trigger looks for ended runs, and how long a chain may get
AFTER_POLL_SECONDS = 5
MAX_CHAIN = 5
# How often a knowledge trigger looks for newly indexed documents
KNOWLEDGE_POLL_SECONDS = 10
# Handled files that left the folder are forgotten after this long
FORGET_AFTER = timedelta(days=1)
FORGET_EVERY_SECONDS = 3600

Key = tuple[str, str, str]  # project id, flow id, trigger id


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class TriggerNotFound(Exception):
    pass


class TriggerSetupError(Exception):
    """A trigger cannot be switched on (e.g. the mail server is not set up)."""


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


def trigger_channel(project_id: str, flow_id: str) -> str:
    """The broadcaster channel of a flow's trigger events."""
    return f"triggers:{project_id}:{flow_id}"


def publish(project_id: str, flow_id: str, trigger_id: str, outcome: str | None = None,
            execution_id: str | None = None) -> None:
    broadcaster.publish_nowait(trigger_channel(project_id, flow_id), TriggerEvent(
        flow_id=flow_id, trigger_id=trigger_id, outcome=outcome, execution_id=execution_id))
    project_events.publish(project_id, ProjectEvent(kind="triggers_changed"))  # the dashboard's list


class _Shown(dict):
    """Per-trigger state the panel shows (files waiting, a watch's last
    look, the next time): a change is an event, so the panel need not ask."""

    def __setitem__(self, key: Key, value: Any) -> None:
        changed = self.get(key) != value
        super().__setitem__(key, value)
        if changed:
            publish(*key)


async def sleep_until(target: datetime) -> None:
    while (remaining := (target - now_utc()).total_seconds()) > 0:
        await asyncio.sleep(min(remaining, MAX_SLEEP_SECONDS))


class TriggerService:
    """The triggers of all registered projects in this server process
    (module instance `trigger_service`)."""

    def __init__(self) -> None:
        self._projects: dict[str, _ProjectTriggers] = {}
        self._tasks: dict[Key, asyncio.Task] = {}
        self._next: dict[Key, datetime] = _Shown()
        self._waiting: dict[Key, int] = _Shown()  # folder, mail, watch: events waiting for their turn
        self._looks: dict[Key, tuple[datetime, str | None, str | None]] = _Shown()  # watch: when, value, error
        # watch: events of the last look still waiting for the previous run to end
        self._pending: dict[Key, list[trigger_watch.Candidate]] = {}
        # Webhooks switched on: token hash -> (project, flow id, trigger)
        self._hooks: dict[str, tuple[ProjectContext, str, FlowTrigger]] = {}
        self._rate = trigger_webhook.RateLimit()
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
        self._waiting.clear()
        self._looks.clear()
        self._pending.clear()
        self._hooks.clear()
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
                if trigger.webhook:
                    token = state.token or await self._new_token(project, flow_id, trigger.id)
                    self._hooks[trigger_webhook.token_hash(token)] = (project, flow_id, trigger)
                    continue  # no loop: requests come to it
                key = (project.id, flow_id, trigger.id)
                self._tasks[key] = asyncio.create_task(
                    self._run(key, project, flow_id, trigger, state), name=f"vaf-trigger-{flow_id}-{trigger.id}"
                )

    async def _switched_on(self, project: ProjectContext) -> frozenset:
        states = await asyncio.to_thread(trigger_store.states, project.db_path)
        return frozenset(key for key, state in states.items() if state.enabled)

    def _cancel(self, project_id: str) -> None:
        for token, (project, _, _) in list(self._hooks.items()):
            if project.id == project_id:
                del self._hooks[token]
        for key in [k for k in self._tasks if k[0] == project_id]:
            self._tasks.pop(key).cancel()
            self._next.pop(key, None)
            self._waiting.pop(key, None)
            self._looks.pop(key, None)

    # --- the schedule -------------------------------------------------------------

    async def _run(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                   state: trigger_store.StateRecord) -> None:
        if trigger.folder:
            await self._watch(key, project, flow_id, trigger)
            return
        if trigger.mail:
            await self._watch_mail(key, project, flow_id, trigger)
            return
        if trigger.watch:
            await self._watch_tool(key, project, flow_id, trigger)
            return
        if trigger.after:
            await self._watch_runs(key, project, flow_id, trigger)
            return
        if trigger.knowledge:
            await self._watch_knowledge(key, project, flow_id, trigger)
            return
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

    # --- the folder ---------------------------------------------------------------

    async def _watch(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """Looks into the folder every FOLDER_POLL_SECONDS; new ready files
        start runs one after another (the next when the previous ended)."""
        previous: dict[str, tuple[int, int]] = {}
        last_error = ""
        forgotten_at = 0.0
        while True:
            try:
                folder = trigger_folder.folder_dir(project, trigger)
                files = await asyncio.to_thread(trigger_folder.list_files, folder, trigger.patterns)
                ready = trigger_folder.ready(files, previous, time.time())
                previous = {f.name: (f.size, f.mtime_ns) for f in files}
                new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                              [f.key for f in ready])
                waiting = [f for f in ready if f.key in new]
                self._waiting[key] = len(waiting)
                for file in waiting:
                    if await self._busy(project, flow_id, trigger):
                        break  # its turn comes when the previous run ended
                    await self.fire_file(project, flow_id, trigger, file)
                    self._waiting[key] -= 1
                if time.monotonic() - forgotten_at > FORGET_EVERY_SECONDS:
                    await asyncio.to_thread(trigger_store.forget_gone, project.db_path, flow_id, trigger.id,
                                            [f.key for f in files], now_utc() - FORGET_AFTER)
                    forgotten_at = time.monotonic()
                last_error = ""
            except Exception as err:
                if str(err) != last_error:  # once per problem, not every few seconds
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
                    last_error = str(err)
            await asyncio.sleep(FOLDER_POLL_SECONDS)

    async def fire_file(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                        file: trigger_folder.FolderFile, manual: bool = False) -> TriggerFireInfo | None:
        """Starts a run with the file in its work folder; None if another
        process took the file."""
        if not await asyncio.to_thread(trigger_store.claim_file, project.db_path, flow_id, trigger.id, file.key):
            return None
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, file.name)
        session = trigger.session or f"flow-{flow_id}-{uuid.uuid4().hex[:8]}"
        outcome, reason, execution_id, placed = "started", None, None, None
        try:
            destination = await asyncio.to_thread(session_dir, project, session, True)
            placed = await asyncio.to_thread(trigger_folder.place, file, destination, trigger.move)
            inputs = {**trigger.inputs, trigger.input: placed.name}
            outcome, reason, execution_id = await self._start(project, flow_id, session, inputs)
        except Exception as err:
            outcome, reason = "failed", str(err) or type(err).__name__
        if outcome != "started" and placed is not None:
            await asyncio.to_thread(trigger_folder.undo, file, placed, trigger.move)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started":
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' for {file.name} "
                        f"(run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' for {file.name}: {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=file.name)

    @staticmethod
    async def _finish(project: ProjectContext, flow_id: str, trigger_id: str, fire_id: int, outcome: str,
                      reason: str | None, execution_id: str | None = None) -> None:
        """The fire's outcome in the log, and as an event for the run view."""
        await asyncio.to_thread(trigger_store.finish, project.db_path, fire_id, outcome, reason, execution_id)
        publish(project.id, flow_id, trigger_id, outcome, execution_id)

    async def _baseline(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> str:
        """Switched on: the folder exists, and the files already in it are
        not new. Returns what the log says: which folder, what is left alone."""
        folder = trigger_folder.folder_dir(project, trigger)
        await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
        files = await asyncio.to_thread(trigger_folder.list_files, folder, trigger.patterns)
        await asyncio.to_thread(trigger_store.mark_seen, project.db_path, flow_id, trigger.id, [f.key for f in files])
        which = f" matching {', '.join(trigger.patterns)}" if trigger.patterns else ""
        return (f"watching {folder} every {FOLDER_POLL_SECONDS:g} s for new files{which}; "
                f"{len(files)} file(s) already there are left alone")

    @staticmethod
    def _no_new_file(project: ProjectContext, trigger: FlowTrigger) -> str:
        """Why a test fire found nothing: which folder, and what lies in it
        (files from before the switch, files the pattern leaves out)."""
        folder = trigger_folder.folder_dir(project, trigger)
        if not folder.is_dir():
            return f"No folder {folder}."
        matching = trigger_folder.list_files(folder, trigger.patterns)
        others = len(trigger_folder.list_files(folder, [])) - len(matching)
        notes = []
        if matching:
            notes.append(f"{len(matching)} file(s) there count as seen: they were there when the trigger was "
                         "switched on, or ran already; put a new file in (or a copy under another name)")
        if others > 0:
            notes.append(f"{others} file(s) do not match {', '.join(trigger.patterns)}")
        return f"No new file in {folder}" + (": " + "; ".join(notes) if notes else "") + "."

    async def _next_file(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> TriggerFireInfo:
        """A test fire of a folder trigger: the oldest new file, now."""
        busy = await self._busy(project, flow_id, trigger)
        if not busy:
            folder = trigger_folder.folder_dir(project, trigger)
            files = trigger_folder.settled(
                await asyncio.to_thread(trigger_folder.list_files, folder, trigger.patterns), time.time())
            new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                          [f.key for f in files])
            for file in (f for f in files if f.key in new):
                info = await self.fire_file(project, flow_id, trigger, file, manual=True)
                if info is not None:
                    return info
        reason = busy or await asyncio.to_thread(self._no_new_file, project, trigger)
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned, True)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=True, outcome="skipped", reason=reason)

    # --- mail ---------------------------------------------------------------------

    async def _watch_mail(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """Looks into the mail folder every `poll`; new mails start runs one
        after another."""
        poll = every_seconds(trigger.poll, "poll")
        last_error = ""
        while True:
            try:
                await self._look_mail(key, project, flow_id, trigger)
                last_error = ""
            except Exception as err:
                if str(err) != last_error:  # once per problem, not every look
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
                    last_error = str(err)
            await asyncio.sleep(poll)

    async def _look_mail(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        states = await asyncio.to_thread(trigger_store.states, project.db_path, flow_id)
        state = states.get((flow_id, trigger.id))
        cursor = trigger_mail.Cursor.parse(state.cursor if state else None)
        if cursor is None:  # switched on by an older version or the cursor was lost
            await self._mail_baseline(project, flow_id, trigger)
            return
        validity, uids = await asyncio.to_thread(trigger_mail.look, project, trigger, cursor)
        if validity != cursor.validity:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}': the mail folder '{trigger.mail}' was "
                           "recreated (new UIDVALIDITY); mails from now on count as new.")
            await self._mail_baseline(project, flow_id, trigger)
            return
        self._waiting[key] = len(uids)
        for uid in uids:
            if await self._busy(project, flow_id, trigger):
                break  # its turn comes when the previous run ended
            try:
                await self.fire_mail(project, flow_id, trigger, validity, uid)
            except trigger_mail.SenderUnchecked as err:
                # Not proven, not refused: this mail and the ones after it wait
                self._looks[key] = (now_utc(), None, f"{err}; tried again on the next look.")
                logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}': {err}; tried again on the next look.")
                return
            await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id,
                                    str(trigger_mail.Cursor(validity, uid)))
            self._waiting[key] -= 1
        if self._looks.get(key, (None, None, None))[2]:
            self._looks[key] = (now_utc(), None, None)  # DNS answers again

    async def _mail_baseline(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """The mails in the folder now are not new."""
        missing = trigger_mail.missing_settings(project)
        if missing:
            raise TriggerSetupError(project.missing_env_message("IMAP", missing, "IMAP_"))
        try:
            cursor = await asyncio.to_thread(trigger_mail.baseline, project, trigger)
        except Exception as err:
            raise TriggerSetupError(f"Mail folder '{trigger.mail}': {err}") from err
        await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id, str(cursor))

    async def fire_mail(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger, validity: str,
                        uid: int, manual: bool = False) -> TriggerFireInfo | None:
        """Starts a run with the mail; None if another process took it. A
        test fire neither claims the mail nor marks or moves it. A sender
        `senders` does not let in starts nothing (skipped, the mail stays);
        one DNS could not prove raises SenderUnchecked on a look: the mail
        is tried again on the next one."""
        claim = f"mail|{trigger.mail}|{validity}|{uid}"
        if not manual and not await asyncio.to_thread(
                trigger_store.claim_file, project.db_path, flow_id, trigger.id, claim):
            return None
        planned = now_utc()
        session = trigger.session or f"flow-{flow_id}-{uuid.uuid4().hex[:8]}"
        outcome, reason, execution_id, mail, refused = "failed", None, None, None, None
        try:
            destination = await asyncio.to_thread(session_dir, project, session, True)
            mail = await asyncio.to_thread(trigger_mail.fetch, project, trigger, uid, destination)
            declared = {f.name for f in (await self._flow(project, flow_id)).inputs}
            values = mail.values(trigger.mail or "INBOX")
            if declared:
                values = {name: value for name, value in values.items() if name in declared}
            outcome, reason, execution_id = await self._start(project, flow_id, session,
                                                              {**trigger.inputs, **values})
        except trigger_mail.SenderRefused as err:
            outcome, reason, refused = "skipped", str(err), err.label
        except trigger_mail.SenderUnchecked as err:
            if not manual:
                await asyncio.to_thread(trigger_store.forget_keys, project.db_path, flow_id, trigger.id, [claim])
                raise
            outcome, reason = "skipped", str(err)
        except Exception as err:
            reason = str(err) or type(err).__name__
        subject = mail.label() if mail else refused or f"mail {uid}"
        if outcome == "started" and not manual:
            try:
                await asyncio.to_thread(trigger_mail.after_start, project, trigger, uid)
            except Exception as err:  # the run is going; say why the mail stayed
                reason = f"The run started, but the mail was not marked or moved: {err}"
        elif outcome != "started" and mail:
            for path in mail.attachments:  # no run to read them
                await asyncio.to_thread(path.unlink, True)
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, subject)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started" and not reason:
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' for mail '{subject}' "
                        f"(run {execution_id}, {project.slug}).")
        elif outcome == "started":  # the run goes on; the mail stayed where it was
            logger.warning(f"Trigger '{trigger.id}' started flow '{flow_id}' for mail '{subject}' "
                           f"(run {execution_id}, {project.slug}), but: {reason}")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' for mail '{subject}': {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=subject)

    async def _newest_mail(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> TriggerFireInfo:
        """A test fire of a mail trigger: the newest matching mail, now."""
        reason = await self._busy(project, flow_id, trigger)
        if not reason:
            missing = trigger_mail.missing_settings(project)
            if missing:
                raise TriggerSetupError(project.missing_env_message("IMAP", missing, "IMAP_"))
            uid = await asyncio.to_thread(trigger_mail.newest, project, trigger)
            if uid is not None:
                info = await self.fire_mail(project, flow_id, trigger, "test", uid, manual=True)
                assert info is not None  # a test fire claims nothing
                return info
            reason = f"No mail{' matching the search' if trigger.search else ''} in '{trigger.mail}'."
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned, True)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=True, outcome="skipped", reason=reason)

    # --- watch --------------------------------------------------------------------

    async def _watch_tool(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """Calls the tool every `watch.every` and fires what it finds."""
        assert trigger.watch is not None
        every = every_seconds(trigger.watch.every, "watch.every")
        last_error = ""
        forgotten_at = 0.0
        while True:
            try:
                present = await self._look_watch(key, project, flow_id, trigger)
                last_error = ""
                if present is not None and time.monotonic() - forgotten_at > FORGET_EVERY_SECONDS:
                    # Items that left the list long ago may come back as new
                    await asyncio.to_thread(trigger_store.forget_gone, project.db_path, flow_id, trigger.id,
                                            present, now_utc() - timedelta(days=30))
                    forgotten_at = time.monotonic()
            except Exception as err:
                self._looks[key] = (now_utc(), self._looks.get(key, (None, None, None))[1], str(err))
                if str(err) != last_error:  # once per problem, not every look
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
                    last_error = str(err)
            # Until the next look: events still waiting start as soon as the
            # previous run ended, without calling the tool again (an API)
            deadline = time.monotonic() + every
            while (left := deadline - time.monotonic()) > 0:
                if not self._pending.get(key):
                    await asyncio.sleep(left)
                    break
                await asyncio.sleep(min(FOLDER_POLL_SECONDS, left))
                try:
                    await self._fire_pending(key, project, flow_id, trigger)
                except Exception as err:
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")

    async def _look_watch(self, key: Key, project: ProjectContext, flow_id: str,
                          trigger: FlowTrigger) -> list[str] | None:
        """One look; returns the keys of an item list (for forgetting gone
        items), else None."""
        spec = trigger.watch
        assert spec is not None
        data = await asyncio.to_thread(trigger_watch.probe, project, flow_id, trigger)
        look = trigger_watch.evaluate(trigger, data)
        self._looks[key] = (now_utc(), trigger_watch.preview(data), None)
        states = await asyncio.to_thread(trigger_store.states, project.db_path, flow_id)
        state = states.get((flow_id, trigger.id))
        cursor = state.cursor if state else None

        if not spec.items and not spec.when and not spec.once_per:
            # A changed result: claimed by swapping the cursor (its fingerprint)
            if cursor == look.digest:
                self._waiting[key] = 0
                return None
            if cursor is not None and await self._busy(project, flow_id, trigger):
                self._waiting[key] = 1  # fires on a later look, if it still differs
                return None
            if await asyncio.to_thread(trigger_store.swap_cursor, project.db_path, flow_id, trigger.id,
                                       cursor, look.digest) and cursor is not None:
                await self.fire_watch(project, flow_id, trigger, look.candidates[0], claim=False)
            self._waiting[key] = 0
            return None

        rearm = [c.key for c in look.candidates if not c.fires]
        await asyncio.to_thread(trigger_store.forget_keys, project.db_path, flow_id, trigger.id, rearm)
        firing = list({c.key: c for c in look.candidates if c.fires}.values())
        if cursor is None:
            await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id, "looked")
            if not spec.when:  # without a condition the first look is the baseline
                await asyncio.to_thread(trigger_store.mark_seen, project.db_path, flow_id, trigger.id,
                                        [c.key for c in firing])
                return [c.key for c in look.candidates] if spec.items else None
        new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                      [c.key for c in firing])
        self._pending[key] = [c for c in firing if c.key in new]
        await self._fire_pending(key, project, flow_id, trigger)
        return [c.key for c in look.candidates] if spec.items else None

    async def _fire_pending(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """Starts the waiting events one after the other, in the tool's
        order, as far as the previous run lets them (one run at a time)."""
        pending = self._pending.get(key) or []
        while pending and not await self._busy(project, flow_id, trigger):
            # Claimed in the database: a test fire may have taken it meanwhile
            await self.fire_watch(project, flow_id, trigger, pending.pop(0))
        self._waiting[key] = len(pending)

    async def fire_watch(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                         candidate: trigger_watch.Candidate, manual: bool = False,
                         claim: bool = True) -> TriggerFireInfo | None:
        """Starts a run for an event; None if another process took it (or
        a look, before a test fire)."""
        if claim and not await asyncio.to_thread(
                trigger_store.claim_file, project.db_path, flow_id, trigger.id, candidate.key):
            return None
        planned = now_utc()
        try:
            inputs = trigger_watch.run_inputs(trigger, candidate.context)
            outcome, reason, execution_id = await self._start(project, flow_id, trigger.session, inputs)
        except Exception as err:
            outcome, reason, execution_id = "failed", str(err) or type(err).__name__, None
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, candidate.label)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started":
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' for {candidate.label!r} "
                        f"(run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' for {candidate.label!r}: {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=candidate.label)

    async def _test_watch(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> TriggerFireInfo:
        """A fire by hand: one look now. With items the next new one starts
        a run and counts as seen, like on a look (the next click takes the
        one after it); without, a run starts if the condition holds now.
        Says what the tool returned otherwise."""
        reason = await self._busy(project, flow_id, trigger)
        items = bool(trigger.watch and trigger.watch.items)
        if not reason:
            try:
                data = await asyncio.to_thread(trigger_watch.probe, project, flow_id, trigger)
                look = trigger_watch.evaluate(trigger, data)
            except Exception as err:
                look, reason = None, f"The look failed: {err}"
            if look is not None:
                firing = [c for c in look.candidates if c.fires]
                if items:
                    new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                                  [c.key for c in firing])
                    for candidate in (c for c in firing if c.key in new):
                        info = await self.fire_watch(project, flow_id, trigger, candidate, manual=True)
                        if info is not None:  # else a look took it meanwhile: the next one
                            return info
                    what = (f"no new item ({len(firing)} seen)" if firing else
                            "no items" if not look.candidates else "no item fits the condition")
                elif firing:
                    return await self.fire_watch(project, flow_id, trigger, firing[0], manual=True, claim=False)
                else:
                    what = "the condition does not hold"
                reason = f"Nothing to fire: {what}. The tool returned: {trigger_watch.preview(data)}"
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned, True)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=True, outcome="skipped", reason=reason)

    # --- after another flow -------------------------------------------------------

    async def _watch_runs(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        last_error = ""
        while True:
            try:
                await self._look_runs(key, project, flow_id, trigger)
                last_error = ""
            except Exception as err:
                if str(err) != last_error:
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
                    last_error = str(err)
            await asyncio.sleep(AFTER_POLL_SECONDS)

    def _source(self, flow_id: str, trigger: FlowTrigger) -> tuple[str | None, str]:
        """(source flow or None for any, the flow excluded): never itself."""
        return (None if trigger.after == "*" else trigger.after), flow_id

    async def _look_runs(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        states = await asyncio.to_thread(trigger_store.states, project.db_path, flow_id)
        state = states.get((flow_id, trigger.id))
        try:
            since = datetime.fromisoformat(state.cursor) if state and state.cursor else None
        except ValueError:
            since = None
        if since is None:  # switched on: runs that end from now on
            await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id,
                                    now_utc().isoformat())
            return
        source, exclude = self._source(flow_id, trigger)
        runs = await asyncio.to_thread(repo.ended_since, project.db_path, since, source, trigger.statuses, exclude)
        new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                      [self._end_key(run) for run in runs])
        self._waiting[key] = sum(1 for run in runs if self._end_key(run) in new)
        cursor = since
        for run in runs:
            if self._end_key(run) in new:
                if await self._busy(project, flow_id, trigger):
                    break  # its turn comes when the previous run ended
                await self.fire_after(project, flow_id, trigger, run)
                self._waiting[key] -= 1
            cursor = run.updated_at  # handled (here or by another process): move past it
        if cursor != since:
            await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id,
                                    cursor.isoformat())

    @staticmethod
    def _end_key(run: Any) -> str:
        return f"end|{run.execution_id}|{run.status.value}|{run.updated_at.isoformat()}"

    async def fire_after(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger, source_run: Any,
                         manual: bool = False) -> TriggerFireInfo | None:
        """Starts the flow for the end of `source_run`; None if another
        process took it."""
        if not manual and not await asyncio.to_thread(
                trigger_store.claim_file, project.db_path, flow_id, trigger.id, self._end_key(source_run)):
            return None
        planned = now_utc()
        chain = [*source_run.chain, source_run.flow_id]
        subject = f"{source_run.flow_id} {source_run.status.value} ({source_run.execution_id[:8]})"
        if flow_id in chain or len(chain) > MAX_CHAIN:
            outcome, reason, execution_id = "skipped", (
                f"Loop: this flow is already in the chain {' → '.join(chain)}." if flow_id in chain
                else f"The chain {' → '.join(chain)} is longer than {MAX_CHAIN} flows."), None
        else:
            scope = {"run": {
                "execution_id": source_run.execution_id, "flow_id": source_run.flow_id,
                "status": source_run.status.value, "session_id": source_run.session_id,
                "inputs": source_run.inputs, "output": source_run.output, "error": source_run.error,
                "results": source_run.results,
            }}
            session = source_run.session_id if trigger.share_session else trigger.session
            try:
                inputs = trigger_watch.resolver.resolve_value(dict(trigger.inputs), scope, "inputs")
                outcome, reason, execution_id = await self._start(project, flow_id, session, inputs, chain)
            except Exception as err:
                outcome, reason, execution_id = "failed", str(err) or type(err).__name__, None
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, subject)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started":
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' after {subject} "
                        f"(run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' after {subject}: {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=subject)

    async def _test_after(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> TriggerFireInfo:
        """A test fire: as if the newest matching run had just ended."""
        reason = await self._busy(project, flow_id, trigger)
        if not reason:
            source, exclude = self._source(flow_id, trigger)
            run = await asyncio.to_thread(repo.latest_ended, project.db_path, source, trigger.statuses, exclude)
            if run is not None:
                info = await self.fire_after(project, flow_id, trigger, run, manual=True)
                assert info is not None  # a test fire claims nothing
                return info
            reason = (f"No run of {'another flow' if source is None else repr(source)} has ended "
                      f"{' or '.join(trigger.statuses)} yet.")
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned, True)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=True, outcome="skipped", reason=reason)

    # --- knowledge ----------------------------------------------------------------

    async def _watch_knowledge(self, key: Key, project: ProjectContext, flow_id: str,
                               trigger: FlowTrigger) -> None:
        last_error = ""
        while True:
            try:
                await self._look_knowledge(key, project, flow_id, trigger)
                last_error = ""
            except Exception as err:
                if str(err) != last_error:
                    logger.error(f"Trigger '{trigger.id}' of flow '{flow_id}' ({project.slug}): {err}")
                    last_error = str(err)
            await asyncio.sleep(KNOWLEDGE_POLL_SECONDS)

    async def _knowledge_baseline(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        """Switched on: the documents indexed now are not new."""
        documents = await asyncio.to_thread(trigger_knowledge.indexed, project.db_path, trigger)
        await asyncio.to_thread(trigger_store.mark_seen, project.db_path, flow_id, trigger.id,
                                [d.key for d in documents])
        await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id,
                                now_utc().isoformat())

    async def _look_knowledge(self, key: Key, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> None:
        states = await asyncio.to_thread(trigger_store.states, project.db_path, flow_id)
        state = states.get((flow_id, trigger.id))
        try:
            since = datetime.fromisoformat(state.cursor) if state and state.cursor else None
        except ValueError:
            since = None
        if since is None:
            await self._knowledge_baseline(project, flow_id, trigger)
            return
        documents = await asyncio.to_thread(trigger_knowledge.indexed, project.db_path, trigger, since)
        new = await asyncio.to_thread(trigger_store.unseen, project.db_path, flow_id, trigger.id,
                                      [d.key for d in documents])
        self._waiting[key] = sum(1 for d in documents if d.key in new)
        cursor = since
        for document in documents:
            if document.key in new:
                if await self._busy(project, flow_id, trigger):
                    break  # its turn comes when the previous run ended
                await self.fire_document(project, flow_id, trigger, document)
                self._waiting[key] -= 1
            cursor = document.indexed_at  # handled (here, elsewhere, or a rebuild): move past it
        if cursor != since:
            await asyncio.to_thread(trigger_store.set_cursor, project.db_path, flow_id, trigger.id,
                                    cursor.isoformat())

    async def fire_document(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                            document: Any, manual: bool = False) -> TriggerFireInfo | None:
        """Starts a run for an indexed document; None if another process took it."""
        if not manual and not await asyncio.to_thread(
                trigger_store.claim_file, project.db_path, flow_id, trigger.id, document.key):
            return None
        planned = now_utc()
        try:
            inputs = trigger_watch.resolver.resolve_value(dict(trigger.inputs), {"file": document.values()}, "inputs")
            outcome, reason, execution_id = await self._start(project, flow_id, trigger.session, inputs)
        except Exception as err:
            outcome, reason, execution_id = "failed", str(err) or type(err).__name__, None
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, document.path)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started":
            logger.info(f"Trigger '{trigger.id}' started flow '{flow_id}' for {document.path} "
                        f"(run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Trigger '{trigger.id}' of flow '{flow_id}' for {document.path}: {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=document.path)

    async def _test_knowledge(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> TriggerFireInfo:
        """A test fire: the most recently indexed document of the folder."""
        reason = await self._busy(project, flow_id, trigger)
        if not reason:
            documents = await asyncio.to_thread(trigger_knowledge.indexed, project.db_path, trigger)
            if documents:
                info = await self.fire_document(project, flow_id, trigger, documents[-1], manual=True)
                assert info is not None  # a test fire claims nothing
                return info
            where = "the knowledge base" if trigger.knowledge == "." else f"'{trigger.knowledge}'"
            reason = f"No indexed document in {where} yet."
        planned = now_utc()
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id, planned, True)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=True, outcome="skipped", reason=reason)

    # --- webhook ------------------------------------------------------------------

    async def _new_token(self, project: ProjectContext, flow_id: str, trigger_id: str) -> str:
        token = trigger_webhook.new_token()
        await asyncio.to_thread(trigger_store.set_token, project.db_path, flow_id, trigger_id, token)
        return token

    def knows(self, token: str) -> bool:
        """A switched-on webhook has this token (checked before the body is read)."""
        return trigger_webhook.token_hash(token) in self._hooks

    async def receive(self, token: str, method: str, headers: dict[str, str], raw: bytes,
                      query: dict[str, str]) -> tuple[int, dict]:
        """A call of a hook URL: (HTTP status, answer). HookRefused for
        requests that start nothing (unknown token, bad signature, …)."""
        entry = self._hooks.get(trigger_webhook.token_hash(token))
        if entry is None:
            raise trigger_webhook.HookRefused(404, "Not found.")
        project, flow_id, trigger = entry
        assert trigger.webhook is not None
        if method == "GET" and not trigger.webhook.get:
            raise trigger_webhook.HookRefused(405, "This hook takes POST (the trigger has no 'get: true').")
        if len(raw) > trigger_webhook.MAX_BODY_BYTES:
            raise trigger_webhook.HookRefused(413, "The body is larger than 1 MB.")
        if not self._rate.allow(f"{project.id}/{flow_id}/{trigger.id}"):
            raise trigger_webhook.HookRefused(429, f"More than {trigger_webhook.RATE_PER_MINUTE} calls a minute.")
        trigger_webhook.check_signature(project, trigger, headers, raw)
        body, text = trigger_webhook.parse_body(raw, headers.get("content-type", ""))
        scope = trigger_webhook.context(body, text, query, headers)
        try:
            key = trigger_webhook.event_key(trigger, scope)
        except ValueError as err:
            raise trigger_webhook.HookRefused(422, str(err)) from None
        if key and not await asyncio.to_thread(trigger_store.claim_file, project.db_path, flow_id, trigger.id, key):
            return 200, {"duplicate": True, "message": "This event started a run before (once_per)."}
        info = await self.fire_hook(project, flow_id, trigger, scope)
        answer = {"outcome": info.outcome, "execution_id": info.execution_id}
        if info.reason:
            answer["reason"] = info.reason
        return (202 if info.outcome == "started" else 422), answer

    async def fire_hook(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger,
                        scope: dict, manual: bool = False) -> TriggerFireInfo:
        planned = now_utc()
        subject = trigger_webhook.label(scope)
        try:
            inputs = trigger_webhook.run_inputs(trigger, scope)
            outcome, reason, execution_id = await self._start(project, flow_id, trigger.session, inputs)
        except Exception as err:
            outcome, reason, execution_id = "failed", str(err) or type(err).__name__, None
        fire_id = await asyncio.to_thread(trigger_store.claim, project.db_path, flow_id, trigger.id,
                                          planned, manual, subject)
        if fire_id is not None:
            await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
        if outcome == "started":
            logger.info(f"Webhook '{trigger.id}' started flow '{flow_id}' (run {execution_id}, {project.slug}).")
        else:
            logger.warning(f"Webhook '{trigger.id}' of flow '{flow_id}': {outcome}: {reason}")
        return TriggerFireInfo(planned_at=planned, fired_at=now_utc(), manual=manual, outcome=outcome,
                               reason=reason, execution_id=execution_id, subject=subject)

    async def rotate(self, project: ProjectContext, flow_id: str, trigger_id: str) -> TriggerInfo:
        """A new URL; the old one stops working at once."""
        trigger = await self._find(project, flow_id, trigger_id)
        if not trigger.webhook:
            raise TriggerSetupError(f"Trigger '{trigger_id}' is not a webhook.")
        await self._new_token(project, flow_id, trigger_id)
        logger.info(f"Webhook '{trigger_id}' of flow '{flow_id}' got a new URL ({project.slug}).")
        await self.reload(project)
        publish(project.id, flow_id, trigger_id)  # another window shows the switch too
        return next(info for info in await self.list(project, flow_id) if info.id == trigger_id)

    # --- firing -------------------------------------------------------------------

    async def _start(self, project: ProjectContext, flow_id: str, session: str | None,
                     inputs: dict, chain: list[str] | None = None) -> tuple[str, str | None, str | None]:
        """(outcome, reason, execution id) of starting a run."""
        try:
            run = await flow_run_manager.start(project, flow_id, FlowRunRequest(
                session_id=session, inputs=inputs, chain=chain or []))
            return "started", None, run.execution_id
        except FlowCheckFailed as err:
            return "failed", "Flow check: " + "; ".join(p.message for p in err.problems), None
        except Exception as err:
            return "failed", str(err) or type(err).__name__, None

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
            outcome, reason, execution_id = await self._start(project, flow_id, trigger.session,
                                                              dict(trigger.inputs))
        await self._finish(project, flow_id, trigger.id, fire_id, outcome, reason, execution_id)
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
            await self._finish(project, flow_id, trigger.id, fire_id, "skipped", reason)
            logger.info(f"Trigger '{trigger.id}' of flow '{flow_id}': {reason}")

    async def _busy(self, project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> str | None:
        """Why the trigger's previous run blocks a new one, or None."""
        execution_id = await asyncio.to_thread(trigger_store.last_started, project.db_path, flow_id, trigger.id)
        if not execution_id:
            return None
        run = await asyncio.to_thread(repo.load_run, project.db_path, execution_id)
        if run is None or run.status not in BUSY:
            return None
        if run.status is FlowRunStatus.AWAITING_INPUT and trigger.kind not in SLOT_KINDS and not trigger.session:
            # A queue of files, mails, events: while a person reviews one, the
            # model would idle; the next one runs up to its own review. A slot
            # (schedule, every) still skips: a second daily report is not new
            # work. A shared session keeps the order: one run at a time.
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
                pattern=trigger.patterns, move=trigger.move,
                search=trigger.search, poll=trigger.poll if trigger.mail else None, move_to=trigger.move_to,
            )
            if trigger.knowledge:
                info.pattern = trigger.patterns
                info.waiting = self._waiting.get((project.id, flow_id, trigger.id), 0)
                result.append(info)
                continue
            if trigger.after:
                info.statuses = trigger.statuses
                info.waiting = self._waiting.get((project.id, flow_id, trigger.id), 0)
                result.append(info)
                continue
            if trigger.webhook:
                info.poll = None
                if state.token:
                    info.url = trigger_webhook.url(state.token)
                spec = trigger.webhook
                if spec.signature_secret and not project.get_env(spec.signature_secret):
                    info.problem = f"The signature secret {spec.signature_secret} is not set in the project's .env."
                result.append(info)
                continue
            if trigger.watch:
                key = (project.id, flow_id, trigger.id)
                info.poll, info.when, info.waiting = trigger.watch.every, trigger.watch.when, self._waiting.get(key, 0)
                info.last_look, info.last_value, info.last_error = self._looks.get(key, (None, None, None))
                try:
                    trigger_watch.check_tool(trigger)
                except ValueError as err:
                    info.problem = str(err)
                result.append(info)
                continue
            if trigger.mail:
                key = (project.id, flow_id, trigger.id)
                info.waiting, info.senders = self._waiting.get(key, 0), trigger.sender_list
                info.last_error = self._looks.get(key, (None, None, None))[2]
                missing = trigger_mail.missing_settings(project)
                if missing:
                    info.problem = project.missing_env_message("IMAP", missing, "IMAP_")
                result.append(info)
                continue
            if trigger.folder:
                info.waiting = self._waiting.get((project.id, flow_id, trigger.id), 0)
                try:
                    if state.enabled and not trigger_folder.folder_dir(project, trigger).is_dir():
                        info.problem = f"The folder '.forge/inbox/{trigger.folder}' does not exist (any more)."
                except PermissionError as err:
                    info.problem = str(err)
                result.append(info)
                continue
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
        trigger = await self._find(project, flow_id, trigger_id)
        detail = ""
        if enabled and trigger.folder:
            detail = ": " + await self._baseline(project, flow_id, trigger)
        if enabled and trigger.mail:
            await self._mail_baseline(project, flow_id, trigger)  # TriggerSetupError: stays off
        if enabled and trigger.webhook:
            spec = trigger.webhook
            if spec.signature_secret and not project.get_env(spec.signature_secret):
                raise TriggerSetupError(f"The signature secret {spec.signature_secret} is not set in the project's .env.")
            states = await asyncio.to_thread(trigger_store.states, project.db_path, flow_id)
            if not (states.get((flow_id, trigger_id)) or trigger_store.StateRecord()).token:
                await self._new_token(project, flow_id, trigger_id)
        if enabled and trigger.knowledge:
            await asyncio.to_thread(trigger_store.reset, project.db_path, flow_id, trigger_id)
            await self._knowledge_baseline(project, flow_id, trigger)
        if enabled and trigger.after:
            # A new baseline: runs that end from now on
            await asyncio.to_thread(trigger_store.reset, project.db_path, flow_id, trigger_id)
        if enabled and trigger.watch:
            try:
                trigger_watch.check_tool(trigger)
            except ValueError as err:
                raise TriggerSetupError(str(err)) from err
            await asyncio.to_thread(trigger_store.reset, project.db_path, flow_id, trigger_id)
        await asyncio.to_thread(trigger_store.set_enabled, project.db_path, flow_id, trigger_id, enabled, now_utc())
        logger.info(f"Trigger '{trigger_id}' of flow '{flow_id}' switched {'on' if enabled else 'off'} "
                    f"({project.slug}){detail}.")
        await self.reload(project)
        return next(info for info in await self.list(project, flow_id) if info.id == trigger_id)

    async def fire_now(self, project: ProjectContext, flow_id: str, trigger_id: str) -> TriggerFireInfo:
        """A test fire: the trigger's inputs and session, now, whether it is
        switched on or not; its schedule is not moved."""
        trigger = await self._find(project, flow_id, trigger_id)
        if trigger.folder:
            return await self._next_file(project, flow_id, trigger)
        if trigger.mail:
            return await self._newest_mail(project, flow_id, trigger)
        if trigger.watch:
            return await self._test_watch(project, flow_id, trigger)
        if trigger.after:
            return await self._test_after(project, flow_id, trigger)
        if trigger.knowledge:
            return await self._test_knowledge(project, flow_id, trigger)
        if trigger.webhook:
            # A test with the trigger's example as body (no signature, no once_per)
            example = trigger.webhook.example
            text = example if isinstance(example, str) else json.dumps(example if example is not None else {})
            scope = trigger_webhook.context(example if example is not None else {}, text, {}, {})
            return await self.fire_hook(project, flow_id, trigger, scope, manual=True)
        planned = now_utc()
        # Its slot is the moment of the click; should the schedule have taken
        # exactly that one, the next microsecond is free
        while (info := await self.fire(project, flow_id, trigger, planned, manual=True)) is None:
            planned += timedelta(microseconds=1)
        return info

    async def overview(self, project: ProjectContext) -> tuple[list[TriggerInfo], int]:
        """The switched-on triggers of all flows (the dashboard), the next
        to fire first, and how many are off."""
        known = self._projects.get(project.id)
        flows = known.flows if known else (await asyncio.to_thread(scan_flows, project))[1] or {}
        infos: list[TriggerInfo] = []
        for flow_id in sorted(flows):
            try:
                infos.extend(await self.list(project, flow_id))
            except Exception as err:  # a flow file broken since the scan: its own view says why
                logger.warning(f"Triggers of flow '{flow_id}' for the dashboard: {err}")
        on = [info for info in infos if info.enabled]
        far = datetime.max.replace(tzinfo=timezone.utc)
        on.sort(key=lambda info: (info.next_fire or far, info.flow_id, info.id))
        return on, len(infos) - len(on)

    async def _triggers_of(self, project: ProjectContext, flow_id: str) -> list[FlowTrigger]:
        return (await self._flow(project, flow_id)).triggers

    async def _flow(self, project: ProjectContext, flow_id: str):
        loader = FlowLoaderService()
        info = await asyncio.to_thread(loader.get_flow_info, flow_id, Path(project.path))
        return info.config

    async def _find(self, project: ProjectContext, flow_id: str, trigger_id: str) -> FlowTrigger:
        for trigger in await self._triggers_of(project, flow_id):
            if trigger.id == trigger_id:
                return trigger
        raise TriggerNotFound(f"Flow '{flow_id}' has no trigger '{trigger_id}'.")


trigger_service = TriggerService()
