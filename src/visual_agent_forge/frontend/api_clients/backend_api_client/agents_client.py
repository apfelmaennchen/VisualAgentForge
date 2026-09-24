from typing import List, Optional, Tuple

import httpx


class AgentsClient:
    """Sub-client for /api/v1/agents."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> Tuple[List[str], Optional[str]]:
        """The ids of the project's agents."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/agents",
                timeout=5.0
            )
            if res.status_code == 200:
                return res.json().get("agents", []), None
            return [], f"Failed to fetch agents ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"
