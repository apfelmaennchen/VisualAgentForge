from typing import List, Optional, Tuple

import httpx

from visual_agent_forge.schemas.tasks import (
    TaskPromptRequest,
    TaskPromptResponse,
    TaskSummary,
    TaskSummaryListResponse,
)


class TasksClient:
    """Sub-client for /api/v1/tasks."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def list(self) -> Tuple[List[TaskSummary], Optional[str]]:
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/tasks", timeout=5.0)
            if res.status_code == 200:
                return TaskSummaryListResponse.model_validate(res.json()).tasks, None
            return [], f"Failed to fetch tasks ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"

    async def prompt(self, task_id: str, inputs: dict[str, str]) -> Tuple[Optional[str], Optional[str]]:
        """The task's prompt with the inputs, or (None, error)."""
        try:
            res = await self._client.post(
                f"{self._base_url}/api/v1/tasks/{task_id}/prompt",
                json=TaskPromptRequest(inputs=inputs).model_dump(), timeout=10.0,
            )
            if res.status_code == 200:
                return TaskPromptResponse.model_validate(res.json()).prompt, None
            detail = res.json().get("detail") if res.headers.get("content-type", "").startswith("application/json") else res.text
            return None, str(detail)
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
