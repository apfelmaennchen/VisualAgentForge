import json
from typing import AsyncGenerator, Dict, Any, Optional, Tuple
import httpx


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

    async def cancel(self, job_id: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Bricht einen laufenden Job ab."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/cancel"
        try:
            res = await self._client.post(url, timeout=10.0)
            if res.status_code == 200:
                return res.json(), None
            return None, f"Failed to cancel job ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error cancelling job: {e}"

    async def stream(self, job_id: str) -> AsyncGenerator[Dict[str, Any], None]:
        """Streamt Events für einen laufenden Job via SSE."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/stream"

        async with self._client.stream("GET", url, timeout=None) as response:
            if response.status_code != 200:
                yield {
                    "type": "error",
                    "message": f"Stream failed with status {response.status_code}",
                }
                return

            current_event_type = None

            async for line in response.aiter_lines():
                if not line:
                    continue

                if line.startswith("event:"):
                    current_event_type = line[6:].strip()
                elif line.startswith("data:"):
                    data_str = line[5:].strip()
                    try:
                        data = json.loads(data_str)
                        if isinstance(data, dict) and current_event_type:
                            data.setdefault("type", current_event_type)
                        yield data if isinstance(data, dict) else {"type": "message", "content": data}
                    except json.JSONDecodeError:
                        yield {"type": current_event_type or "message", "raw_data": data_str}

                # Resette Event-Typ nach der Verarbeitung
                current_event_type = None