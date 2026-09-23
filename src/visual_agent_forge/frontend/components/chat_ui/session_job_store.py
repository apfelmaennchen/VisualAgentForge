from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from visual_agent_forge.backend.core.logger import logger

# Todo no backend code on frontend
from visual_agent_forge.backend.schemas.job_stream_event import (
    ErrorEvent,
    StepContent,
    StepContentLive,
    StopEvent,
    StreamUpdateEvent,
)


@dataclass
class JobState:
    job_id: str
    session_id: str
    agent_id: str
    status: str = "running"  # running, finished, failed, cancelled
    steps: list[dict[str, Any]] = field(default_factory=list)
    final_answer: str = ""
    version: int = 0  # Zähler für UI-Reaktivität


class SessionJobStore:
    """Zentraler Store für Hintergrund-Jobs & Stream-Zustände."""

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
                # exc_info=True, damit Fehler aus Subscribern (z. B. _poll_store_state)
                # nicht mehr lautlos verschluckt werden.
                logger.error(f"Error in job store subscriber: {e}", exc_info=True)

    def get_active_job_for_session(self, session_id: str) -> JobState | None:
        job_id = self._session_active_job.get(session_id)
        if job_id:
            return self._jobs.get(job_id)
        return None

    def _cleanup_job(self, session_id: str, job_id: str) -> None:
        """Entfernt einen abgeschlossenen/gescheiterten Job vollständig aus dem
        Store. Ohne das bleibt _jobs für die Prozesslaufzeit ein Leak, da hier
        vorher nur die Session->Job-Zuordnung entfernt wurde, nicht der Job
        selbst."""
        if self._session_active_job.get(session_id) == job_id:
            del self._session_active_job[session_id]
        self._jobs.pop(job_id, None)

    async def start_and_listen_job(self, session_id: str, agent_id: str, prompt: str):
        # 1. SOFORT einen temporären Job-Zustand anlegen -> Header erscheint sofort!
        temp_job_id = (
            f"job-pending-{uuid.uuid4().hex[:6]}"
            if "uuid" in globals()
            else f"job-pending-{id(prompt)}"
        )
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
            # 2. Jetzt den echten Job beim Backend anfordern
            job_id, err = await self.api_client.jobs.start(
                agent_id=agent_id, session_id=session_id, prompt=prompt
            )
            if err or not job_id:
                state.status = "failed"
                state.final_answer = f"Fehler beim Starten des Jobs: {err}"
                state.version += 1
                self._notify(session_id, state)
                self._cleanup_job(session_id, temp_job_id)
                return

            # 3. Auf die echte Job-ID umstellen
            del self._jobs[temp_job_id]
            state.job_id = job_id
            self._jobs[job_id] = state
            self._session_active_job[session_id] = job_id
            state.version += 1
            self._notify(session_id, state)

            # 4. Stream-Worker im Hintergrund starten
            task = asyncio.create_task(self._stream_worker(state))
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

        except Exception as e:
            logger.error(f"Error starting job: {e}")
            state.status = "failed"
            state.version += 1
            self._notify(session_id, state)
            self._cleanup_job(session_id, state.job_id)

    async def _stream_worker(self, state: JobState):
        try:
            async for event in self.api_client.jobs.stream(state.job_id):
                if isinstance(event, StreamUpdateEvent):
                    # content/content_live sind der laufende Antworttext,
                    # keine Ausführungs-Steps (siehe render_message_step /
                    # altes stream_renderer.py) – die werden hier nicht als
                    # Step gerendert.
                    state.steps = [
                        step.model_dump()
                        for step in event.steps
                        if not isinstance(step, (StepContent, StepContentLive))
                    ]

                elif isinstance(event, StopEvent):
                    if event.telemetry is not None and event.telemetry.payload is not None:
                        payload = event.telemetry.payload
                        # payload ist beim Schema bewusst `Any` (strukturierte
                        # Agent-Outputs können dict/list sein) — final_answer
                        # ist aber ein reiner Anzeigetext, deshalb hier sicher
                        # zu str machen statt ui.markdown() mit einem dict zu
                        # crashen.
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

            state.status = "finished"
        except Exception as e:
            if state.status == "cancelled":
                # Erwarteter Verbindungsabbruch durch stop_execution() –
                # keine Fehlermeldung/Traceback, nur ein kurzer Hinweis.
                logger.info(f"Stream für Job {state.job_id} durch Abbruch beendet.")
            else:
                logger.error(
                    f"Error streaming job {state.job_id}: {e}", exc_info=True
                )
                state.status = "failed"
        finally:
            state.version += 1
            self._notify(state.session_id, state)
            self._cleanup_job(state.session_id, state.job_id)