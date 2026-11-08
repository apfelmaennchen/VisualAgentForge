from typing import List, Optional, Tuple

import httpx

from visual_agent_forge.schemas.agents import (
    AgentContextCost,
    AgentFile,
    AgentInfo,
    AgentNameResponse,
    SystemPromptPreview,
)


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
                return AgentNameResponse.model_validate(res.json()).agents, None
            return [], f"Failed to fetch agents ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"

    async def fetch_config(self, agent_id: str) -> Tuple[Optional[AgentInfo], Optional[str]]:
        """One agent's parsed config (model, tools, its own session, …)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/agents/{agent_id}", timeout=5.0)
            if res.status_code == 200:
                return AgentInfo.model_validate(res.json()), None
            return None, f"Failed to read agent '{agent_id}' ({res.status_code})"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"

    async def fetch_file(self, agent_id: str) -> Tuple[Optional[AgentFile], Optional[str]]:
        """An agent's file for the inspector: the project's, else the built-in one
        (None without error: no such agent yet)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/agents/{agent_id}/file", timeout=5.0)
            if res.status_code == 200:
                return AgentFile.model_validate(res.json()), None
            if res.status_code == 404:
                return None, None
            return None, f"Failed to read agent '{agent_id}' ({res.status_code})"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"

    async def system_prompt(self, content: str, task: bool = False) -> Tuple[Optional[SystemPromptPreview], Optional[str]]:
        """The system prompt a run sends the agent (its file's text, saved or
        not), and what VAF adds to it; no model call."""
        try:
            res = await self._client.post(f"{self._base_url}/api/v1/agents/system-prompt",
                                          json={"content": content, "task": task}, timeout=30.0)
            if res.status_code == 200:
                return SystemPromptPreview.model_validate(res.json()), None
            try:
                detail = res.json().get("detail")
            except ValueError:
                detail = None
            return None, str(detail or f"Building the prompt failed ({res.status_code})")
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"

    async def measure_context(self, content: str) -> Tuple[Optional[AgentContextCost], Optional[str]]:
        """What the agent (its file's text, saved or not) fills before the first
        question, counted by its model: a few seconds, it loads the model."""
        try:
            res = await self._client.post(f"{self._base_url}/api/v1/agents/context",
                                          json={"content": content}, timeout=180.0)
            if res.status_code == 200:
                return AgentContextCost.model_validate(res.json()), None
            try:
                detail = res.json().get("detail")
            except ValueError:
                detail = None
            return None, str(detail or f"Measuring failed ({res.status_code})")
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
