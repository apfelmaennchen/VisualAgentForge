import httpx
from typing import Optional, Any, Tuple, Dict

class ProjectsClient:
    """Sub-client for handling all /api/v1/projects/... backend endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def resolve(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Resolves api-key to project via the /api/v1/projects/resolve backend endpoint."""
        url = f"{self._base_url}/api/v1/projects/resolve"

        try:
            res = await self._client.get(url, timeout=5.0)
            if res.status_code == 200:
                return res.json(), None
            return None, f"Failed to resolve project ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"