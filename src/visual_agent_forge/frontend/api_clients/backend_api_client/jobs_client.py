from typing import AsyncGenerator, Optional, Tuple
import httpx

from pydantic import ValidationError

# ToDo No backend imports in the frontend
from visual_agent_forge.backend.schemas.job_stream_event import (
    ErrorEvent,
    JobStreamEvent,
    JobStreamEventAdapter,
)


class JobsClient:
    """Sub-Client für alle /api/v1/jobs/... Endpunkte."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def start(self, agent_id: str, session_id: str, prompt: str) -> Tuple[Optional[str], Optional[str]]:
        """Startet einen Ausführungs-Job."""
        url = f"{self._base_url}/api/v1/jobs/run"
        payload = {"agent_id": agent_id, "prompt": prompt, "session_id": session_id}
        try:
            res = await self._client.post(url, json=payload, timeout=10.0)
            if res.status_code in (200, 201):
                return res.json().get("job_id"), None
            return None, f"Failed to start job ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error starting job: {e}"

    async def cancel(self, job_id: str) -> Tuple[Optional[dict], Optional[str]]:
        """Bricht einen laufenden Job ab."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/cancel"
        try:
            res = await self._client.post(url, timeout=10.0)
            if res.status_code == 200:
                return res.json(), None
            return None, f"Failed to cancel job ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error cancelling job: {e}"

    async def stream(self, job_id: str) -> AsyncGenerator[JobStreamEvent, None]:
        """Streamt Events für einen laufenden Job via SSE.

        Jedes Event wird gegen das gemeinsame Schema
        (visual_agent_forge.schemas.job_stream_events) validiert und als
        typisiertes Objekt (StreamUpdateEvent/StopEvent/ErrorEvent)
        geliefert — kein Dict-Key-Raten mehr. Ein Schema-Mismatch
        zwischen Backend und diesem Client wird dadurch als sichtbares
        ErrorEvent zugestellt, statt lautlos ins Leere zu laufen.
        """
        url = f"{self._base_url}/api/v1/jobs/{job_id}/stream"

        async with self._client.stream("GET", url, timeout=None) as response:
            if response.status_code != 200:
                yield ErrorEvent(
                    message=f"Stream failed with status {response.status_code}"
                )
                return

            async for line in response.aiter_lines():
                if not line or not line.startswith("data:"):
                    # Backend sendet ausschließlich data:-Zeilen (siehe jobs.py
                    # stream_job), keine event:-Zeilen — leere/Keep-Alive-
                    # Kommentarzeilen (": keep-alive") landen ebenfalls hier.
                    continue

                data_str = line[5:].strip()
                try:
                    yield JobStreamEventAdapter.validate_json(data_str)
                except ValidationError as exc:
                    yield ErrorEvent(message=f"Malformed stream event: {exc}")