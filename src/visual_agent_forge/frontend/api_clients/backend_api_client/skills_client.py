from typing import Tuple, List, Optional, Dict, Any

import httpx


class SkillsClient:
    """Sub-Client for all /api/v1/skills... endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def fetch_available(self) -> Tuple[List[str], Optional[str]]:
        """Fetches all available skills from the backend."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/skills",
                timeout=5.0
            )
            if res.status_code == 200:
                result = []
                skills = res.json().get("skills")
                for skill in skills:
                    result.append(skill.get("name",""))
                result.append("*")
                return result, None
            return [], f"Failed to fetch skills ({res.status_code})"
        except httpx.HTTPError as e:
            return [], f"Error connecting to backend: {e}"

    async def get_details(self, skill_name: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Loads details for a specific skill."""
        if not skill_name:
            return None, "Skill name must not be empty"

        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/skills/{skill_name}",
                timeout=5.0
            )
            if res.status_code == 200:
                return res.json(), None
            elif res.status_code == 404:
                return None, f"Skill '{skill_name}' not found"
            return None, f"Failed to fetch details for '{skill_name}' ({res.status_code})"
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"