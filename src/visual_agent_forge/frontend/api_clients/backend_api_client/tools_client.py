from typing import Tuple, List, Optional, Dict, Any

import httpx


class ToolsClient:
    """Sub-Client for all /api/v1/tools... endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> Tuple[List[str], Optional[str]]:
        """Fetches all available tools from the backend."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/tools",
                timeout=5.0
            )
            if res.status_code == 200:
                result = []
                tools = res.json().get("tools")
                for tool in tools:
                    result.append(tool.get("name",""))
                result.append("*")
                return result, None
            return [], f"Failed to fetch skills ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"
