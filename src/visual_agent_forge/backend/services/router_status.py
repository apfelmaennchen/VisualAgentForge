"""
Router status - what the VAF Router serves, for the dashboard
=============================================================
VAF talks to OLLAMA_HOST; when a VAF Router listens there, its status
path says which servers are behind it, and the versions of the local
Gufo and FastFlowLM. A plain Ollama answers 404: then there is none.
"""

from __future__ import annotations

import logging

import httpx
from pydantic import ValidationError

from visual_agent_forge.config import settings
from visual_agent_forge.schemas.dashboard import RouterStatus

logger = logging.getLogger("vaf")

PATH = "/vaf-router/status"  # vaf_router.status.PATH; not imported: the router is a program of its own
TIMEOUT = 3.0  # the first call asks podman and flm for their versions


async def fetch(client: httpx.AsyncClient | None = None) -> RouterStatus | None:
    """The router's status, None without a router (or if it does not answer)."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT)
    try:
        answer = await client.get(f"{settings.OLLAMA_URL}{PATH}")
        if answer.status_code != 200:
            return None
        return RouterStatus.model_validate(answer.json())
    except (httpx.HTTPError, ValueError, ValidationError) as error:
        logger.debug("No VAF Router status at %s: %s", settings.OLLAMA_URL, error)
        return None
    finally:
        if own:
            await client.aclose()
