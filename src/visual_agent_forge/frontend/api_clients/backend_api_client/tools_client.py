from typing import List, Optional, Tuple

import httpx
from pydantic import ValidationError

from visual_agent_forge.schemas.tools import ToolInfo, ToolInfoListResponse


class ToolsClient:
    """Sub-client for /api/v1/tools."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_infos(self) -> Tuple[List[ToolInfo], Optional[str]]:
        """All tools with category, description, parameters, approval rule
        and settings (for the tool selector and its help)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/tools", timeout=5.0)
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"
        if res.status_code != 200:
            return [], f"Failed to fetch tools ({res.status_code})"
        try:
            return ToolInfoListResponse.model_validate(res.json()).tools, None
        except ValidationError as e:
            return [], f"Unexpected tools response: {e}"
