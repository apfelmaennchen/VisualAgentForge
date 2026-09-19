from typing import Any, Dict, List, Optional, Tuple
import httpx

from visual_agent_forge.config import settings


class OllamaClient:
    """API client for direct communication with a local or remote Ollama server using httpx."""

    def __init__(self, host: Optional[str] = None, timeout: float = 3.0):
        """
        Args:
            host: Base URL of the Ollama instance. Defaults to settings.DEFAULT_OLLAMA_HOST.
            timeout: Default request timeout in seconds.
        """
        self.host = (host or settings.DEFAULT_OLLAMA_HOST).rstrip("/")
        self.timeout = timeout
        self._client = httpx.AsyncClient(timeout=self.timeout)

    async def close(self):
        """Closes the underlying HTTP client session."""
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def get_running_models(self) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        """Fetches active/loaded models from the Ollama instance (`/api/ps`).

        Returns:
            Tuple of (list_of_running_models, error_message)
        """
        url = f"{self.host}/api/ps"
        try:
            response = await self._client.get(url)
            if response.status_code == 200:
                models = response.json().get("models", [])
                return models, None

            return [], f"API error: Received HTTP {response.status_code}"

        except httpx.ConnectError:
            return (
                [],
                f"Could not connect to Ollama at {self.host}. Is `ollama serve` running?",
            )
        except httpx.HTTPError as e:
            return [], str(e)
        except Exception as e:
            return [], str(e)

    async def get_version(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Fetches server version information (`/api/version`).

        Returns:
            Tuple of (version_dict, error_message)
        """
        url = f"{self.host}/api/version"
        try:
            response = await self._client.get(url)
            if response.status_code == 200:
                return response.json(), None

            return None, f"API error: Received HTTP {response.status_code}"

        except httpx.ConnectError:
            return (
                None,
                f"Could not connect to Ollama at {self.host}. Is `ollama serve` running?",
            )
        except httpx.HTTPError as e:
            return None, str(e)
        except Exception as e:
            return None, str(e)

    async def get_local_models(self) -> Tuple[Tuple[List[str], int], Optional[str]]:
        """Fetches all installed/available models from the Ollama instance (`/api/tags`)
        and determines the index of the default model defined in settings.

        Returns:
            Tuple of ((model_list, default_index), error_message)
        """
        url = f"{self.host}/api/tags"
        try:
            response = await self._client.get(url)
            if response.status_code == 200:
                raw_models = response.json().get("models", [])

                models = []
                for m in raw_models:
                    if isinstance(m, dict):
                        name = m.get("model") or m.get("name")
                        if name:
                            models.append(name)

                model_list = sorted(models) if models else [settings.DEFAULT_MODEL]

                # Index des Default-Modells ermitteln
                default_index = 0
                for i, model_name in enumerate(model_list):
                    if settings.DEFAULT_MODEL.lower() in model_name.lower():
                        default_index = i
                        break

                return (model_list, default_index), None

            return ([settings.DEFAULT_MODEL], 0), f"API error: Received HTTP {response.status_code}"

        except httpx.ConnectError:
            return (
                ([settings.DEFAULT_MODEL], 0),
                f"Could not connect to Ollama at {self.host}. Is `ollama serve` running?",
            )
        except httpx.HTTPError as e:
            return ([settings.DEFAULT_MODEL], 0), str(e)
        except Exception as e:
            return ([settings.DEFAULT_MODEL], 0), str(e)