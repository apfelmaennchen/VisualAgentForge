from typing import Optional, Tuple

import httpx

from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_text
from visual_agent_forge.schemas.projects import CreateProjectRequest, CreateProjectResponse, ProjectInfo


class ProjectsClient:
    """Sub-client for handling all /api/v1/projects/... backend endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def resolve(self) -> Tuple[Optional[ProjectInfo], Optional[str]]:
        """Resolves api-key to project via the /api/v1/projects/resolve backend endpoint."""
        url = f"{self._base_url}/api/v1/projects/resolve"

        try:
            res = await self._client.get(url, timeout=5.0)
            if res.status_code == 200:
                return ProjectInfo.model_validate(res.json()), None
            return None, f"Failed to resolve project ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"

    async def create(self, name: str, slug: str) -> Tuple[Optional[CreateProjectResponse], Optional[str]]:
        """Creates a project (POST /api/v1/projects/). The response holds the
        project's API key; the backend keeps only its hash."""
        url = f"{self._base_url}/api/v1/projects/"
        try:
            res = await self._client.post(url, json=CreateProjectRequest(name=name, slug=slug).model_dump(), timeout=60.0)
            if res.status_code == 201:
                return CreateProjectResponse.model_validate(res.json()), None
            return None, f"Could not create the project ({res.status_code}): {error_text(res)}"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
