from visual_agent_forge.config import settings
from typing import Optional, Any
import httpx

from visual_agent_forge.frontend.api_clients.backend_api_client.agents_client import AgentsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.dashboard_client import DashboardClient
from visual_agent_forge.frontend.api_clients.backend_api_client.files_client import FilesClient
from visual_agent_forge.frontend.api_clients.backend_api_client.flows_client import FlowsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.jobs_client import JobsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.knowledge_client import KnowledgeClient
from visual_agent_forge.frontend.api_clients.backend_api_client.projects_client import ProjectsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.sessions_client import SessionsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.skills_client import SkillsClient
from visual_agent_forge.frontend.api_clients.backend_api_client.tasks_client import TasksClient
from visual_agent_forge.frontend.api_clients.backend_api_client.tools_client import ToolsClient


class BackendApiClient:
    """The Backend API Client combines all Sub-Clients in a unified async manner,

    supporting both real network calls and direct ASGI app transport.
    """

    def __init__(
        self,
        api_key: str,
        api_url: Optional[str] = None,
        app: Optional[Any] = None,
        timeout: float = 30.0,
    ):
        self.api_url = (api_url or settings.API_URL).rstrip("/")
        self.app = app

        headers = {
            "X-API-Key": api_key,
        }

        # Client mit ASGITransport für In-Process/Testing oder direktem Netzwerk-Transport initialisieren
        if self.app:
            base = self.api_url if self.api_url.startswith("http") else "http://internal"
            self._client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app),
                base_url=base,
                headers=headers,
                timeout=timeout,
            )
        else:
            self._client = httpx.AsyncClient(
                headers=headers,
                follow_redirects=True,
                timeout=timeout,
            )

        # Sub-Clients erhalten die konfigurierte httpx.AsyncClient-Instanz
        self.sessions = SessionsClient(self._client, self.api_url)
        self.knowledge = KnowledgeClient(self._client, self.api_url)
        self.agents = AgentsClient(self._client, self.api_url)
        self.jobs = JobsClient(self._client, self.api_url)
        self.projects = ProjectsClient(self._client, self.api_url)
        self.skills = SkillsClient(self._client, self.api_url)
        self.tasks = TasksClient(self._client, self.api_url)
        self.files = FilesClient(self._client, self.api_url)
        self.tools = ToolsClient(self._client, self.api_url)
        self.flows = FlowsClient(self._client, self.api_url)
        self.dashboard = DashboardClient(self._client, self.api_url)

    async def close(self):
        """Close the async HTTP Client session."""
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()