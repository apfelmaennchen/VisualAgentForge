"""
Visual Agent Forge - Flow Run Manager
=====================================
Owns the lifecycle of flow runs in this process: starts them as background
tasks, handles pause/resume/cancel/restart, persists every state change to
the project DB and broadcasts it as FlowStreamEvent on the channel
"flow:<execution_id>".

The executor itself stays free of HTTP/SSE/DB concerns; the manager plugs
into it as FlowRunListener.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from visual_agent_forge.backend.core import project_events
from visual_agent_forge.backend.core.job_broadcaster import JobBroadcaster, broadcaster
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.processes import owned_elsewhere
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import session_notices
from visual_agent_forge.backend.services.flows import flow_files, flow_report, run_record
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows.flow_executor_service import (
    FlowExecutorService,
)
from visual_agent_forge.backend.services.flows.step_handlers.hitl_handler import (
    validate_answer,
)
from visual_agent_forge.schemas.flow_runs import (
    FlowInputRequest,
    FlowRestartRequest,
    FlowRunRequest,
    FlowRunState,
    FlowRunStatus,
    FlowRunStatusEvent,
    FlowRunSummary,
    FlowStepEvent,
    FlowStopEvent,
    StepRunState,
    StepRunStatus,
    utc_now,
)
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem
from visual_agent_forge.schemas.forms import validate_form_values


CHANGED_FLOW = (
    "The flow was changed after this run started (its steps, inputs, scripts or output). "
    "Continuing would run a version you did not see when it started or at its review: "
    "restart it from a step (earlier results are kept) or start it again."
)


def flow_version(flow_config: FlowConfig) -> str:
    """A fingerprint of what a run executes. A run continues only with the
    version it started with: a step inserted before a review would otherwise
    run after the person's approval, unseen, and step positions would shift."""
    executed = flow_config.model_dump(
        mode="json", include={"inputs", "session_history", "steps", "output", "inline_scripts"})
    return hashlib.sha256(json.dumps(executed, sort_keys=True).encode()).hexdigest()[:16]


def _check_unchanged(run: FlowRunState, flow_config: FlowConfig) -> None:
    if run.flow_version != flow_version(flow_config):
        raise FlowRunConflict(CHANGED_FLOW)


class FlowRunNotFound(Exception):
    pass


class FlowRunConflict(Exception):
    """The requested action is not possible in the run's current state."""


class FlowInputInvalid(Exception):
    """Run inputs or a HITL answer do not match the declared fields."""


class FlowCheckFailed(Exception):
    """The consistency check found errors; the run was not started."""

    def __init__(self, problems: list[FlowProblem]) -> None:
        self.problems = problems
        super().__init__(f"{len(problems)} problem(s) found")


def flow_channel(execution_id: str) -> str:
    return f"flow:{execution_id}"


def dump_state(run: FlowRunState) -> str:
    # fallback=str: step results can be arbitrary script return values
    return run.model_dump_json(fallback=str)


@dataclass
class _ActiveRun:
    run: FlowRunState
    project: ProjectContext
    task: asyncio.Task | None = None
    pause_requested: bool = False
    save_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class _PersistingListener:
    """Broadcasts every change immediately and persists it (serialized per
    run, so a slow earlier write never overwrites a newer state)."""

    def __init__(self, manager: FlowRunManager, active: _ActiveRun) -> None:
        self._manager = manager
        self._active = active
        self._status: FlowRunStatus | None = None

    async def on_step(self, run: FlowRunState, step: StepRunState) -> None:
        self._manager.publish(run, FlowStepEvent(step=step.model_copy(deep=True)))
        await self._manager.save(self._active)

    async def on_run(self, run: FlowRunState) -> None:
        self._manager.publish(
            run,
            FlowRunStatusEvent(
                status=run.status, current_index=run.current_index, error=run.error,
                output=run.output, output_from=run.output_from, output_error=run.output_error,
            ),
        )
        await self._manager.save(self._active)
        if run.status != self._status:
            # A review begins or ends: the badge of what waits counts again (after
            # the save, so it reads the new status)
            self._status = run.status
            project_events.waiting_changed(self._active.project.id)


class FlowRunManager:
    def __init__(
        self,
        executor: FlowExecutorService | None = None,
        event_broadcaster: JobBroadcaster = broadcaster,
    ) -> None:
        self.executor = executor or FlowExecutorService()
        self.broadcaster = event_broadcaster
        self._active: dict[str, _ActiveRun] = {}
        # Notes for the session that started a run are numbered when the run
        # stops; a later stop's note may be written first (the run was
        # continued at once), and an earlier one must not replace it then
        self._note_order = itertools.count()
        self._note_written: dict[str, int] = {}
        # A thread lock, not an asyncio one: this manager lives as long as
        # the module, an asyncio.Lock binds to the first event loop it waits
        # on and then fails on another (tests, the CLI); the note is written
        # in a worker thread anyway
        self._note_lock = threading.Lock()

    # --- queries ---------------------------------------------------------

    def is_active(self, execution_id: str) -> bool:
        return execution_id in self._active

    def _active_run(self, project: ProjectContext, execution_id: str) -> _ActiveRun | None:
        """The running run, if it belongs to this project: a key of another
        project must not see, pause or cancel it."""
        active = self._active.get(execution_id)
        return active if active is not None and active.project.id == project.id else None

    def active_ids(self) -> list[str]:
        """Runs a worker of this process is driving right now."""
        return list(self._active)

    async def wait(self, execution_id: str) -> None:
        """Returns when the run's current drive ends (completed, failed,
        cancelled, paused or waiting for input); used by the CLI."""
        active = self._active.get(execution_id)
        if active and active.task:
            await asyncio.shield(active.task)

    async def get(self, project: ProjectContext, execution_id: str) -> FlowRunState:
        active = self._active_run(project, execution_id)
        if active:
            return active.run

        run = await asyncio.to_thread(repo.load_run, project.db_path, execution_id)
        if run is None:
            raise FlowRunNotFound(execution_id)

        if run.status is FlowRunStatus.RUNNING and not owned_elsewhere(
            await asyncio.to_thread(repo.run_pid, project.db_path, execution_id)
        ):
            # Persisted as running, no worker here and its process is gone:
            # the server or CLI stopped mid-run. Make that visible and
            # resumable. (Still running in another process, e.g. a `vaf`
            # CLI run: shown as it is.)
            run.status = FlowRunStatus.FAILED
            run.error = "Interrupted: the server stopped while this run was active."
            run.updated_at = utc_now()
            await asyncio.to_thread(repo.save_run, project.db_path, run, dump_state(run))
        return run

    async def list(
        self, project: ProjectContext, flow_id: str | None = None, limit: int = 20
    ) -> list[FlowRunSummary]:
        return await asyncio.to_thread(repo.list_runs, project.db_path, flow_id, limit)

    # --- lifecycle -------------------------------------------------------

    async def start(
        self, project: ProjectContext, flow_ref: str, request: FlowRunRequest
    ) -> FlowRunState:
        flow_config = await self._load_flow(project, flow_ref)
        inputs = request.inputs
        if flow_config.inputs:
            # Declared inputs: types, required fields and defaults are applied
            # here, for the UI, the API and the CLI alike
            try:
                inputs = validate_form_values(flow_config.inputs, request.inputs, use_defaults=True)
            except ValueError as exc:
                raise FlowInputInvalid(f"Flow inputs: {exc}") from exc
        if not request.skip_checks:
            problems = await asyncio.to_thread(check_flow, flow_config, project, inputs)
            # A faulty trigger does not block the flow (by hand, other
            # triggers): its own fires fail on its inputs when they start
            errors = [p for p in problems
                      if p.severity == "error" and not (p.field or "").startswith("triggers.")]
            if errors:
                # Nothing is started: better now than after the first steps
                # already spent LLM time
                raise FlowCheckFailed(errors)
        session_id = request.session_id or f"flow-{flow_ref}-{uuid.uuid4().hex[:8]}"
        try:
            # A file the person chose: into the run's work folder, where its tools read
            inputs = await asyncio.to_thread(flow_files.take_files, project, flow_config.inputs, inputs, session_id)
        except (ValueError, PermissionError) as exc:
            raise FlowInputInvalid(f"Flow inputs: {exc}") from exc
        run = FlowRunState(
            execution_id=str(uuid.uuid4()),
            flow_id=flow_ref,
            session_id=session_id,
            inputs=inputs,
            auto_pause_after_step=request.auto_pause_after_step,
            notify_session_id=request.notify_session_id,
            chain=list(request.chain),
            top_level_steps=[step.id for step in flow_config.steps],
            flow_version=flow_version(flow_config),
        )
        await self._launch(project, run, flow_config)
        return run

    async def resume(self, project: ProjectContext, execution_id: str) -> FlowRunState:
        run = await self._get_inactive(project, execution_id)
        if not run.status.can_resume:
            raise FlowRunConflict(
                f"Cannot resume a run with status '{run.status.value}'."
            )
        flow_config = await self._load_flow(project, run.flow_id)
        _check_unchanged(run, flow_config)
        logger.info(f"Flow run '{execution_id}' resumed ({project.slug}).")
        await self._launch(project, run, flow_config)
        return run

    async def restart(
        self, project: ProjectContext, execution_id: str, request: FlowRestartRequest
    ) -> FlowRunState:
        run = await self._get_inactive(project, execution_id)
        flow_config = await self._load_flow(project, run.flow_id)
        step_ids = [step.id for step in flow_config.steps]

        if request.step_id is not None:
            if request.step_id not in step_ids:
                raise FlowRunConflict(f"Unknown top-level step '{request.step_id}'.")
            index = step_ids.index(request.step_id)
        elif request.step_index is not None:
            if not 0 <= request.step_index < len(step_ids):
                raise FlowRunConflict(
                    f"Invalid step_index {request.step_index} "
                    f"(valid: 0..{len(step_ids) - 1})."
                )
            index = request.step_index
        else:
            raise FlowRunConflict("Provide 'step_id' or 'step_index'.")

        run.top_level_steps = step_ids
        # Restarting is the person's choice to go on with the flow as it is now
        run.flow_version = flow_version(flow_config)
        run.purge_from(index)
        logger.info(f"Flow run '{execution_id}' restarted from step '{step_ids[index]}' ({project.slug}).")
        await self._launch(project, run, flow_config)
        return run

    async def submit_input(
        self, project: ProjectContext, execution_id: str, request: FlowInputRequest
    ) -> FlowRunState:
        """Stores a human answer as the result of an awaiting step and
        continues the run (the step is then replayed as completed)."""
        run = await self._get_inactive(project, execution_id)
        if run.status is not FlowRunStatus.AWAITING_INPUT:
            raise FlowRunConflict(f"Run is {run.status.value}, not awaiting input.")
        # Checked before the answer is stored: an approval is for the version shown
        flow_config = await self._load_flow(project, run.flow_id)
        _check_unchanged(run, flow_config)
        state = run.steps.get(request.path)
        if state is None or state.status is not StepRunStatus.AWAITING_INPUT or state.request is None:
            raise FlowRunConflict(f"Step '{request.path}' is not awaiting input.")
        try:
            answer = validate_answer(state.request.get("form") or [], request.values)
            answer = await asyncio.to_thread(flow_files.take_files, project, state.request.get("form") or [],
                                             answer, run.session_id)
        except (ValueError, PermissionError) as exc:
            raise FlowInputInvalid(str(exc)) from exc

        state.result = answer
        state.status = StepRunStatus.COMPLETED
        # Yes/no answers only: text fields can be private (the run keeps them)
        decisions = ", ".join(f"{k}={v}" for k, v in answer.items() if isinstance(v, bool)) \
            if isinstance(answer, dict) else ""
        logger.info(f"Flow run '{execution_id}': input for step '{request.path}' given"
                    + (f" ({decisions})" if decisions else "") + ".")
        state.finished_at = utc_now()
        await self._launch(project, run, flow_config)
        return run

    async def delete(self, project: ProjectContext, execution_id: str) -> None:
        """Removes a finished/paused run from the history. The session with
        the agent turns is not touched."""
        if self.is_active(execution_id):
            raise FlowRunConflict("Cancel the run before deleting it.")
        if not await asyncio.to_thread(repo.delete_run, project.db_path, execution_id):
            raise FlowRunNotFound(execution_id)
        logger.info(f"Flow run '{execution_id}' deleted from the run history ({project.slug}).")
        project_events.waiting_changed(project.id)

    def request_pause(self, project: ProjectContext, execution_id: str) -> FlowRunState:
        active = self._active_run(project, execution_id)
        if not active:
            raise FlowRunConflict("Only running flows can be paused.")
        active.pause_requested = True
        logger.info(f"Flow run '{execution_id}': pause requested.")
        return active.run

    async def cancel(self, project: ProjectContext, execution_id: str) -> FlowRunState:
        logger.info(f"Flow run '{execution_id}': cancel requested ({project.slug}).")
        active = self._active_run(project, execution_id)
        if active and active.task:
            active.task.cancel()
            try:
                await asyncio.shield(active.task)
            except (asyncio.CancelledError, Exception):
                pass
            return active.run

        run = await self.get(project, execution_id)
        if run.status in (FlowRunStatus.COMPLETED, FlowRunStatus.CANCELLED):
            raise FlowRunConflict(f"Run is already {run.status.value}.")
        # Paused/failed run without worker: just mark it cancelled.
        run.status = FlowRunStatus.CANCELLED
        run.updated_at = utc_now()
        await asyncio.to_thread(repo.save_run, project.db_path, run, dump_state(run))
        return run

    # --- internals -------------------------------------------------------

    async def _launch(
        self, project: ProjectContext, run: FlowRunState, flow_config: FlowConfig
    ) -> None:
        # Set before returning to the caller, so the HTTP response and any
        # immediate status request already see the run as running.
        logger.info(f"Flow run '{run.execution_id}' started: flow {run.flow_id}, session {run.session_id}.")
        run.status = FlowRunStatus.RUNNING
        run.error = None
        active = _ActiveRun(run=run, project=project)
        self._active[run.execution_id] = active
        await self.save(active)
        active.task = asyncio.create_task(
            self._drive(active, flow_config), name=f"flow-run-{run.execution_id}"
        )

    async def _drive(self, active: _ActiveRun, flow_config: FlowConfig) -> None:
        run = active.run
        try:
            await self.executor.execute(
                run,
                flow_config,
                active.project,
                listener=_PersistingListener(self, active),
                pause_requested=lambda: active.pause_requested,
            )
        except asyncio.CancelledError:
            pass  # state was already set to cancelled by the executor
        except Exception as exc:  # defensive, the executor handles step errors
            logger.error(f"Flow run '{run.execution_id}' crashed: {exc}", exc_info=True)
            run.status = FlowRunStatus.FAILED
            run.error = str(exc)
        finally:
            # The note is taken now, before the run can be continued
            note = self._note(run, flow_config)
            self._active.pop(run.execution_id, None)
            try:
                await self.save(active)
            finally:
                self.publish(run, FlowStopEvent(status=run.status, error=run.error))
            if run.status in (FlowRunStatus.COMPLETED, FlowRunStatus.FAILED, FlowRunStatus.CANCELLED):
                await self._write_record(active.project, run, flow_config.name or run.flow_id)
            if note is not None:
                await self._notify_session(active.project, run, *note)

    async def _write_record(self, project: ProjectContext, run: FlowRunState, flow_name: str) -> None:
        """The run record into the run's work folder, once the run ended."""
        try:
            await asyncio.to_thread(run_record.write, project, run, flow_name)
        except Exception as exc:  # a missing record must not look like a failed run
            logger.error(f"Flow run '{run.execution_id}': no run record: {exc}", exc_info=True)

    async def record(self, project: ProjectContext, execution_id: str) -> tuple[str, Path]:
        """The run record as it stands now (also of a running run), written
        into the run's work folder: (Markdown, file)."""
        run = await self.get(project, execution_id)
        try:
            flow_name = (await self._load_flow(project, run.flow_id)).name or run.flow_id
        except Exception:
            flow_name = run.flow_id  # the flow file is gone or broken: the run is still on record
        return await asyncio.to_thread(run_record.write, project, run, flow_name)

    def _note(self, run: FlowRunState, flow_config: FlowConfig) -> tuple[int, str] | None:
        """(order, text) of the note for the chat session that started the
        run (start_flow), or None: no such session, or a pause the user asked
        for (no news)."""
        if not run.notify_session_id or run.status is FlowRunStatus.PAUSED:
            return None
        try:
            # With how to read on: from the shortened result alone, Trico
            # explained a dossier he had not read
            return next(self._note_order), flow_report.describe(run, flow_config.name or run.flow_id,
                                                                with_steps=flow_report.is_long(run))
        except Exception as exc:  # a lost note must not look like a failed run
            logger.error(f"Flow run '{run.execution_id}': no note for its session: {exc}", exc_info=True)
            return None

    async def _notify_session(self, project: ProjectContext, run: FlowRunState, order: int, text: str) -> None:
        """Stores the note; the session's next turn gets it (session_notices)."""
        try:
            await asyncio.to_thread(self._write_note, project.db_path, run.notify_session_id,
                                    run.execution_id, order, text)
        except Exception as exc:
            logger.error(f"Flow run '{run.execution_id}': note for its session failed: {exc}", exc_info=True)

    def _write_note(self, db_path: str | Path, session_id: str, execution_id: str, order: int, text: str) -> None:
        """The order check and the write under one lock, so an earlier stop's
        note never replaces a later one."""
        with self._note_lock:
            if order < self._note_written.get(execution_id, -1):
                return  # a newer note on this run is already there
            self._note_written[execution_id] = order
            session_notices.add(db_path, session_id, execution_id, text)

    async def _get_inactive(
        self, project: ProjectContext, execution_id: str
    ) -> FlowRunState:
        if self._active_run(project, execution_id):
            raise FlowRunConflict("Run is currently running.")
        return await self.get(project, execution_id)

    async def _load_flow(self, project: ProjectContext, flow_ref: str) -> FlowConfig:
        return await asyncio.to_thread(
            self.executor.flow_loader.load_flow_by_id, flow_ref, Path(project.path)
        )

    def publish(self, run: FlowRunState, event: object) -> None:
        self.broadcaster.publish_nowait(flow_channel(run.execution_id), event)

    async def save(self, active: _ActiveRun) -> None:
        run = active.run
        run.updated_at = utc_now()
        state_json = dump_state(run)  # snapshot on the event loop
        async with active.save_lock:
            try:
                await asyncio.to_thread(
                    repo.save_run, active.project.db_path, run, state_json
                )
            except Exception as exc:
                # Persistence problems must not kill the run itself.
                logger.error(
                    f"Failed to persist flow run '{run.execution_id}': {exc}",
                    exc_info=True,
                )


flow_run_manager = FlowRunManager()
