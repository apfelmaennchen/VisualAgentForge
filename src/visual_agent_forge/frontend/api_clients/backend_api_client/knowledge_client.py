from typing import Optional, Tuple, Dict, Any, List

import httpx


class KnowledgeClient:
    """Sub-client for Knowledge Base operations (Ingestion & Search)."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def ingest(
        self, sub_path: Optional[str] = None, timeout: float = 300.0
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Triggers document ingestion and vector indexing in the backend."""
        url = f"{self._base_url}/api/v1/knowledge/ingest"
        payload = {"sub_path": sub_path} if sub_path else {}

        try:
            response = await self._client.post(url, json=payload, timeout=timeout)
            if response.status_code == 200:
                return response.json(), None
            return None, f"HTTP {response.status_code}: {response.text}"
        except httpx.HTTPError as e:
            return None, f"Verbindungsfehler bei Ingestion: {e}"

    async def search(
        self,
        query: str,
        sub_path: Optional[str] = None,
        limit: int = 5,
        timeout: float = 15.0,
    ) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """Executes a hybrid vector search (RRF) against the Knowledge Base."""
        url = f"{self._base_url}/api/v1/knowledge/search"
        payload = {
            "query": query,
            "sub_path": sub_path,
            "limit": limit,
        }

        try:
            response = await self._client.post(url, json=payload, timeout=timeout)
            if response.status_code == 200:
                return response.json(), None
            return None, f"HTTP {response.status_code}: {response.text}"
        except httpx.HTTPError as e:
            return None, f"Verbindungsfehler bei der Suche: {e}"