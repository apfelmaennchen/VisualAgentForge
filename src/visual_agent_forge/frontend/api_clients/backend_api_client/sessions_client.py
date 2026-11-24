from __future__ import annotations

from typing import Any

import httpx
from pydantic import ValidationError

from visual_agent_forge.schemas.sessions import (
    SessionClearedResponse,
    SessionListResponse,
    SessionOverviewResponse,
    SessionSummary,
    UISessionHistoryResponse,
)


class SessionsClient:
    """Sub-client for handling all /api/v1/sessions/... backend endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> tuple[list[str], str | None]:
        """Retrieves the list of all available session IDs from the database."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/sessions",
                timeout=5.0,
            )
            if res.status_code == 200:
                sessions = SessionListResponse.model_validate(res.json()).sessions
                return sessions or ["default_session"], None
            return [], f"Failed to fetch sessions ({res.status_code})"
        except (httpx.HTTPError, ValidationError) as e:
            return [], f"Error connecting to backend: {e}"

    async def overview(self) -> tuple[list[SessionSummary], str | None]:
        """Every session with size, last use and archive state (session manager)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/sessions/overview", timeout=15.0)
            if res.status_code == 200:
                return SessionOverviewResponse.model_validate(res.json()).sessions, None
            return [], f"Failed to load the sessions ({res.status_code})"
        except (httpx.HTTPError, ValidationError) as e:
            return [], f"Error connecting to backend: {e}"

    async def set_archived(self, session_id: str, archived: bool) -> str | None:
        """Archives a session (kept, but out of the selectors) or restores it."""
        url = f"{self._base_url}/api/v1/sessions/{session_id}/archive"
        try:
            res = await (self._client.put(url, timeout=5.0) if archived else self._client.delete(url, timeout=5.0))
            return None if res.status_code in (200, 204) else f"Failed ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return f"Error connecting to backend: {e}"

    async def clear_history(self, session_id: str, keep_files: bool = False) -> tuple[list[str], str | None]:
        """Deletes the session's history and work folder (`keep_files`: only
        the history); returns the files that could not be deleted (open in
        another program)."""
        try:
            res = await self._client.delete(
                f"{self._base_url}/api/v1/sessions/{session_id}/history",
                params={"keep_files": "true"} if keep_files else None,
                timeout=5.0,
            )
            if res.status_code == 200:
                return SessionClearedResponse.model_validate(res.json()).kept_files, None
            detail = res.json().get("detail") if res.headers.get("content-type", "").startswith("application/json") else res.text
            return [], f"Failed to clear session ({res.status_code}): {detail}"
        except (httpx.HTTPError, ValidationError) as e:
            return [], f"Error connecting to backend: {e}"

    async def fetch_history(
        self,
        session_id: str,
        max_turns: int | None = 10,
        job_id: str | None = None,
        flow_id: str | None = None,
        flow_execution_id: str | None = None,
        timeout: float = 5.0,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Fetches the message history for a session, preserving 'steps' and

        'telemetry' objects for assistant turns.

        Supports optional telemetry metadata filtering by job_id, flow_id, or
        flow_execution_id. max_turns=0: all turns (a download of the session).
        """
        try:
            params: dict[str, Any] = {}
            if max_turns is not None:
                params["max_turns"] = max_turns
            if job_id:
                params["job_id"] = job_id
            if flow_id:
                params["flow_id"] = flow_id
            if flow_execution_id:
                params["flow_execution_id"] = flow_execution_id

            res = await self._client.get(
                f"{self._base_url}/api/v1/sessions/{session_id}/history",
                params=params,
                timeout=timeout,
            )
            if res.status_code == 404:
                return [], None
            if res.status_code == 200:
                history = UISessionHistoryResponse.model_validate(res.json())
                return [message.model_dump() for message in history.messages], None
            return [], f"Failed to fetch history ({res.status_code}): {res.text}"

        except (httpx.HTTPError, ValidationError) as e:
            return [], f"Error connecting to backend: {e}"
