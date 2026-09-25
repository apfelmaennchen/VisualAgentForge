"""
Visual Agent Forge - Flow Run Store
===================================
Process-wide client-side mirror of flow runs (like SessionJobStore for chat
jobs). Follows a run's SSE stream and, for the agent step that is currently
running, that step's job stream, so the UI can show the agent working live.
Rendering components subscribe and only read from here.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from visual_agent_forge.schemas.flow_runs import (
    FlowInputRequest,
    FlowRestartRequest,
    FlowRunRequest,
    FlowRunState,
    FlowRunStatus,
    FlowRunStatusEvent,
    FlowSnapshotEvent,
    FlowStepEvent,
    FlowStopEvent,
    StepRunState,
    StepRunStatus,
)
from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    StopEvent,
    StreamUpdateEvent,
)

logger = logging.getLogger("vaf")

MAX_CACHED_RUNS = 20


@dataclass
class RunView:
    run: FlowRunState
    # step path -> current agent job steps (StreamUpdateEvent.steps as dicts)
    live_steps: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    streaming: bool = False
    version: int = 0


class FlowRunStore:
    def __init__(self, api_client: Any) -> None:
        self.api_client = api_client
        self._views: dict[str, RunView] = {}
        self._flow_tasks: dict[str, asyncio.Task] = {}
        self._job_tasks: dict[tuple[str, str], asyncio.Task] = {}
        self._subscribers: list[Callable[[str], None]] = []

    # --- subscription ------------------------------------------------------

    def subscribe(self, callback: Callable[[str], None]) -> None:
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[str], None]) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def _notify(self, execution_id: str) -> None:
        view = self._views.get(execution_id)
        if view:
            view.version += 1
        for callback in list(self._subscribers):
            try:
                callback(execution_id)
            except Exception as e:
                logger.error(f"Error in flow run store subscriber: {e}", exc_info=True)

    def get(self, execution_id: str) -> RunView | None:
        return self._views.get(execution_id)

    # --- actions (return an error text or None) ----------------------------

    async def start(
        self,
        flow_id: str,
        inputs: dict[str, Any],
        session_id: str | None = None,
        auto_pause_after_step: bool = False,
        skip_checks: bool = False,
    ) -> tuple[str | None, str | None, list[Any]]:
        """Returns (execution_id, error, problems); problems are set when the
        consistency check blocked the start."""
        response, err, problems = await self.api_client.flows.run(
            flow_id,
            FlowRunRequest(
                session_id=session_id,
                inputs=inputs,
                auto_pause_after_step=auto_pause_after_step,
                skip_checks=skip_checks,
            ),
        )
        if err or response is None:
            return None, err, problems
        await self.attach(response.execution_id)
        return response.execution_id, None, []

    async def attach(self, execution_id: str) -> None:
        """Starts following a run (no-op if already following)."""
        task = self._flow_tasks.get(execution_id)
        if task and not task.done():
            return
        task = asyncio.create_task(self._flow_stream_worker(execution_id))
        self._flow_tasks[execution_id] = task
        task.add_done_callback(
            lambda t, eid=execution_id: self._flow_tasks.pop(eid, None)
            if self._flow_tasks.get(eid) is t
            else None
        )

    async def pause(self, execution_id: str) -> str | None:
        _, err = await self.api_client.flows.pause(execution_id)
        return err

    async def resume(self, execution_id: str) -> str | None:
        _, err = await self.api_client.flows.resume(execution_id)
        if not err:
            await self.attach(execution_id)
        return err

    async def cancel(self, execution_id: str) -> str | None:
        _, err = await self.api_client.flows.cancel(execution_id)
        if not err:
            await self.attach(execution_id)  # picks up the final state
        return err

    async def restart(self, execution_id: str, step_id: str) -> str | None:
        _, err = await self.api_client.flows.restart(
            execution_id, FlowRestartRequest(step_id=step_id)
        )
        if not err:
            view = self._views.get(execution_id)
            if view:
                view.live_steps.clear()
            await self.attach(execution_id)
        return err

    async def submit_input(
        self, execution_id: str, path: str, values: dict[str, Any]
    ) -> str | None:
        """Answers a waiting HITL step; the run continues."""
        _, err = await self.api_client.flows.submit_input(
            execution_id, FlowInputRequest(path=path, values=values)
        )
        if not err:
            await self.attach(execution_id)
        return err

    # --- stream workers ----------------------------------------------------

    async def _flow_stream_worker(self, execution_id: str) -> None:
        try:
            async for event in self.api_client.flows.stream(execution_id):
                view = self._views.get(execution_id)

                if isinstance(event, FlowSnapshotEvent):
                    if view is None:
                        view = RunView(run=event.run)
                        self._views[execution_id] = view
                        self._evict_old_views()
                    else:
                        view.run = event.run
                    view.streaming = True
                    for step in event.run.steps.values():
                        self._sync_job_stream(execution_id, step)

                elif view is None:
                    continue  # no snapshot yet (should not happen)

                elif isinstance(event, FlowStepEvent):
                    step = event.step
                    view.run.steps[step.path] = step
                    if step.status is StepRunStatus.COMPLETED and "." not in step.path:
                        view.run.results[step.step_id] = step.result
                    self._sync_job_stream(execution_id, step)

                elif isinstance(event, FlowRunStatusEvent):
                    view.run.status = event.status
                    view.run.current_index = event.current_index
                    view.run.error = event.error
                    view.run.output = event.output
                    view.run.output_from = event.output_from
                    view.run.output_error = event.output_error

                elif isinstance(event, FlowStopEvent):
                    view.run.status = event.status
                    if event.error:
                        view.run.error = event.error
                    view.streaming = False
                    self._notify(execution_id)
                    break

                self._notify(execution_id)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Flow stream for run {execution_id} failed: {e}", exc_info=True)
        finally:
            view = self._views.get(execution_id)
            if view and view.streaming:
                view.streaming = False
                self._notify(execution_id)

    def _sync_job_stream(self, execution_id: str, step: StepRunState) -> None:
        """Follows the job of a running agent step; stops following once the
        step left 'running' (no need to wait for the job's own stop event)."""
        key = (execution_id, step.path)
        task = self._job_tasks.get(key)
        running = step.status is StepRunStatus.RUNNING and step.step_type == "agent"

        if running and step.job_id:
            if task and not task.done() and getattr(task, "job_id", None) == step.job_id:
                return
            if task:
                task.cancel()
            view = self._views[execution_id]
            view.live_steps[step.path] = []
            task = asyncio.create_task(self._job_stream_worker(execution_id, step.path, step.job_id))
            task.job_id = step.job_id  # type: ignore[attr-defined]
            self._job_tasks[key] = task
            task.add_done_callback(
                lambda t, k=key: self._job_tasks.pop(k, None) if self._job_tasks.get(k) is t else None
            )
        elif not running and task and not task.done():
            task.cancel()

    async def _job_stream_worker(self, execution_id: str, path: str, job_id: str) -> None:
        try:
            async for event in self.api_client.jobs.stream(job_id):
                view = self._views.get(execution_id)
                if view is None:
                    return
                if isinstance(event, StreamUpdateEvent):
                    view.live_steps[path] = [s.model_dump() for s in event.steps]
                    self._notify(execution_id)
                elif isinstance(event, (StopEvent, ErrorEvent)):
                    return
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.info(f"Job stream {job_id} for flow step '{path}' ended: {e}")

    def _evict_old_views(self) -> None:
        """Keeps the cache bounded; drops the oldest runs that are not streaming."""
        if len(self._views) <= MAX_CACHED_RUNS:
            return
        for execution_id in list(self._views):
            view = self._views[execution_id]
            if not view.streaming and execution_id not in self._flow_tasks:
                del self._views[execution_id]
                if len(self._views) <= MAX_CACHED_RUNS:
                    return


def run_is_active(view: RunView | None) -> bool:
    return bool(view and view.run.status is FlowRunStatus.RUNNING)
