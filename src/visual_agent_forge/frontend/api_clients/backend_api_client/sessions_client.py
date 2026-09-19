from typing import Any, Dict, List, Optional, Tuple

import httpx


class SessionsClient:
    """Sub-client for handling all /api/v1/sessions/... backend endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> Tuple[List[str], Optional[str]]:
        """Retrieves the list of all available session IDs from the database."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/sessions",
                timeout=5.0
            )
            if res.status_code == 200:
                payload = res.json()
                sessions = payload.get("sessions") if isinstance(payload, dict) else payload
                return sessions or ["default_session"], None
            return [], f"Failed to fetch sessions ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"

    async def clear_history(self, session_id: str) -> Tuple[bool, Optional[str]]:
        """Clears the chat history and memories for a specific session."""
        try:
            res = await self._client.delete(
                f"{self._base_url}/api/v1/sessions/{session_id}/history",
                timeout=5.0
            )
            if res.status_code in (200, 204):
                return True, None
            return False, f"Failed to clear session ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return False, f"Error connecting to backend: {e}"

    async def fetch_history(self, session_id: str, max_turns: int = 10) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Fetches the message history for a session, guaranteeing that 'steps'
        and 'telemetry' objects are preserved for assistant turns.
        """
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/sessions/{session_id}/history",
                params={"max_turns": max_turns},
                timeout=5.0
            )
            if res.status_code == 404:
                return [], None

            if res.status_code == 200:
                data = res.json()
                raw_list = []
                if isinstance(data, dict):
                    raw_list = data.get("messages") or data.get("history") or []
                elif isinstance(data, list):
                    raw_list = data

                normalized_messages = []
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue

                    normalized_messages.append({
                        "id": item.get("id"),
                        "turn_id": item.get("turn_id"),
                        "step_index": item.get("step_index"),
                        "role": item.get("role", "user"),
                        "content": item.get("content", ""),
                        "steps": item.get("steps") or item.get("turn_sequence") or [],
                        "telemetry": item.get("telemetry"),
                    })

                return normalized_messages, None

            return [], f"Failed to fetch history ({res.status_code}): {res.text}"

        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"

    async def fetch_jobs(
        self, session_id: str, status: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """
        Retrieves all jobs associated with a given session, optionally filtered by status
        (e.g., 'started', 'completed', 'error'). Useful for detecting active background jobs.
        """
        try:
            params = {}
            if status:
                params["status"] = status

            res = await self._client.get(
                f"{self._base_url}/api/v1/sessions/{session_id}/jobs",
                params=params,
                timeout=5.0,
            )

            if res.status_code == 404:
                return [], None

            if res.status_code == 200:
                payload = res.json()
                jobs = payload.get("jobs") if isinstance(payload, dict) else payload
                return jobs or [], None

            return [], f"Failed to fetch jobs ({res.status_code}): {res.text}"

        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"