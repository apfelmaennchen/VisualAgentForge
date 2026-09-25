"""Sub-client for GET /api/v1/dashboard."""

from __future__ import annotations

import httpx
from pydantic import ValidationError

from visual_agent_forge.schemas.dashboard import (
    CleanupRequest,
    CleanupResponse,
    DashboardResponse,
    LogResponse,
    SystemInfo,
)


class DashboardClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._url = f"{base_url}/api/v1/dashboard"

    async def get(self, days: int = 7, limit: int = 50) -> tuple[DashboardResponse | None, str | None]:
        try:
            res = await self._client.get(self._url, params={"days": days, "limit": limit}, timeout=10.0)
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
        if res.status_code != 200:
            return None, f"Dashboard failed ({res.status_code}): {res.text}"
        try:
            return DashboardResponse.model_validate(res.json()), None
        except ValidationError as e:
            return None, f"Unexpected dashboard response: {e}"

    async def system(self) -> tuple[SystemInfo | None, str | None]:
        """Ollama and model status, project statistics. Takes up to a few
        seconds when Ollama does not answer."""
        try:
            res = await self._client.get(f"{self._url}/system", timeout=15.0)
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
        if res.status_code != 200:
            return None, f"System info failed ({res.status_code}): {res.text}"
        try:
            return SystemInfo.model_validate(res.json()), None
        except ValidationError as e:
            return None, f"Unexpected system info: {e}"

    async def log(
        self, limit: int = 300, level: str = "INFO", contains: str = ""
    ) -> tuple[LogResponse | None, str | None]:
        """The newest entries of the VAF log file."""
        try:
            res = await self._client.get(
                f"{self._url}/log", params={"limit": limit, "level": level, "contains": contains}, timeout=10.0
            )
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
        if res.status_code != 200:
            return None, f"Log failed ({res.status_code}): {res.text}"
        try:
            return LogResponse.model_validate(res.json()), None
        except ValidationError as e:
            return None, f"Unexpected log response: {e}"

    async def cleanup(self, request: CleanupRequest) -> tuple[CleanupResponse | None, str | None]:
        try:
            res = await self._client.post(f"{self._url}/cleanup", json=request.model_dump(), timeout=30.0)
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
        if res.status_code != 200:
            return None, f"Cleanup failed ({res.status_code}): {res.text}"
        try:
            return CleanupResponse.model_validate(res.json()), None
        except ValidationError as e:
            return None, f"Unexpected cleanup response: {e}"
