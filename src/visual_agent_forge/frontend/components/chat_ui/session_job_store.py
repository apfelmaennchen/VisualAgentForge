from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    StepContent,
    StepContentLive,
    StopEvent,
    StreamUpdateEvent,
)

# Same "vaf" logger the backend configures via setup_logger(), fetched by name
# so the frontend does not have to import from backend.core.
logger = logging.getLogger("vaf")


@dataclass
class JobState:
    job_id: str
    session_id: str
    agent_id: str
    status: str = "running"  # running, finished, failed, cancelled
    steps: list[dict[str, Any]] = field(default_factory=list)
    final_answer: str = ""
    version: int = 0  # bumped on every change, drives UI reactivity


class SessionJobStore:
    """Central store for background jobs and their stream state."""

    def __init__(self, api_client):
        self.api_client = api_client
        self._jobs: dict[str, JobState] = {}
        self._session_active_job: dict[str, str] = {}
        self._subscribers: list[Callable[[str, JobState], None]] = []
        self._background_tasks: set[asyncio.Task] = set()

    def subscribe(self, callback: Callable[[str, JobState], None]):
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[str, JobState], None]):
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def _notify(self, session_id: str, state: JobState):
        for cb in self._subscribers:
            try:
                cb(session_id, state)
            except Exception as e:
                # exc_info=True so errors raised by subscribers (e.g.
                # _poll_store_state) are not silently swallowed.
                logger.error(f"Error in job store subscriber: {e}", exc_info=True)

    def get_active_job_for_session(self, session_id: str) -> JobState | None:
        job_id = self._session_active_job.get(session_id)
        if job_id:
            return self._jobs.get(job_id)
        return None

    def _cleanup_job(self, session_id: str, job_id: str) -> None:
        """Removes a finished/failed job from the store completely. Removing
        only the session->job mapping would leak the JobState in _jobs for
        the lifetime of the process."""
        if self._session_active_job.get(session_id) == job_id:
            del self._session_active_job[session_id]
        self._jobs.pop(job_id, None)

    async def start_and_listen_job(
        self,
        session_id: str,
        agent_id: str,
        prompt: str | None = None,
        task_id: str | None = None,
        task_inputs: dict | None = None,
    ):
        # 1. Create a temporary job state IMMEDIATELY so the header shows up
        #    before the backend has even answered.
        temp_job_id = f"job-pending-{uuid.uuid4().hex[:6]}"
        state = JobState(
            job_id=temp_job_id,
            session_id=session_id,
            agent_id=agent_id,
            status="running",
        )
        self._jobs[temp_job_id] = state
        self._session_active_job[session_id] = temp_job_id
        state.version += 1
        self._notify(session_id, state)

        try:
            # 2. Now request the real job from the backend
            job_id, err = await self.api_client.jobs.start(
                agent_id=agent_id, session_id=session_id, prompt=prompt,
                task_id=task_id, task_inputs=task_inputs,
            )
            if err or not job_id:
                state.status = "failed"
                state.final_answer = f"Failed to start job: {err}"
                state.version += 1
                self._notify(session_id, state)
                self._cleanup_job(session_id, temp_job_id)
                return

            # 3. Switch over to the real job id
            del self._jobs[temp_job_id]
            state.job_id = job_id
            self._jobs[job_id] = state
            self._session_active_job[session_id] = job_id
            state.version += 1
            self._notify(session_id, state)

            # 4. Start the stream worker in the background
            task = asyncio.create_task(self._stream_worker(state))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        except Exception as e:
            logger.error(f"Error starting job: {e}", exc_info=True)
            state.status = "failed"
            state.version += 1
            self._notify(session_id, state)
            self._cleanup_job(session_id, state.job_id)

    def attach(self, session_id: str, job_id: str, agent_id: str) -> JobState:
        """Follows a job started elsewhere (a flow step, another tab) so the
        chat shows it live. No-op if the session already has an active job."""
        active = self.get_active_job_for_session(session_id)
        if active is not None:
            return active
        state = JobState(job_id=job_id, session_id=session_id, agent_id=agent_id, status="running")
        self._jobs[job_id] = state
        self._session_active_job[session_id] = job_id
        state.version += 1
        self._notify(session_id, state)
        task = asyncio.create_task(self._stream_worker(state))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return state

    async def _stream_worker(self, state: JobState):
        try:
            async for event in self.api_client.jobs.stream(state.job_id):
                if isinstance(event, StreamUpdateEvent):
                    # content/content_live are the running answer text, not
                    # execution steps (see render_message_step / the old
                    # stream_renderer.py), so they are not rendered as steps.
                    state.steps = [
                        step.model_dump()
                        for step in event.steps
                        if not isinstance(step, (StepContent, StepContentLive))
                    ]

                elif isinstance(event, StopEvent):
                    if event.reason == "cancelled":
                        state.status = "cancelled"
                    if event.telemetry is not None and event.telemetry.payload is not None:
                        payload = event.telemetry.payload
                        # payload is deliberately `Any` in the schema
                        # (structured agent outputs can be dict/list), but
                        # final_answer is display text only — convert it to
                        # str here instead of crashing ui.markdown() with a
                        # dict.
                        state.final_answer = (
                            payload
                            if isinstance(payload, str)
                            else json.dumps(payload, ensure_ascii=False, indent=2)
                        )
                    state.version += 1
                    self._notify(state.session_id, state)
                    break

                elif isinstance(event, ErrorEvent):
                    state.status = "failed"
                    state.final_answer = f"Backend error: {event.message}"
                    state.version += 1
                    self._notify(state.session_id, state)
                    return

                state.version += 1
                self._notify(state.session_id, state)

            # Don't overwrite "cancelled" (set by stop_execution() or a
            # cancelled StopEvent) with "finished".
            if state.status == "running":
                state.status = "finished"
        except Exception as e:
            if state.status == "cancelled":
                # Expected connection drop caused by stop_execution() —
                # no error/traceback, just a short note.
                logger.info(f"Stream for job {state.job_id} ended by cancellation.")
            else:
                logger.error(
                    f"Error streaming job {state.job_id}: {e}", exc_info=True
                )
                state.status = "failed"
        finally:
            state.version += 1
            self._notify(state.session_id, state)
            self._cleanup_job(state.session_id, state.job_id)