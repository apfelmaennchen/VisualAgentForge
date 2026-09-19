from typing import Tuple, List, Optional, Dict, Any

import httpx


class AgentsClient:
    """Sub-Client für alle /api/v1/agents/... Endpunkte."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> Tuple[List[str], Optional[str]]:
        """Holt die Liste aller verfügbaren Agents."""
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

    async def get_details(self, agent_name: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Holt die detaillierte Konfiguration eines spezifischen Agents."""
        if not agent_name:
            return None, "Agent name must not be empty"

        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/agents/{agent_name}",
                timeout=5.0
            )
            if res.status_code == 200:
                return res.json(), None
            elif res.status_code == 404:
                return None, f"Agent '{agent_name}' not found"
            return None, f"Failed to fetch details for '{agent_name}' ({res.status_code})"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"