"""
Visual Agent Forge - API error handlers
=======================================
Turns the project errors of every endpoint into HTTP answers. A request
with a wrong or missing API key is always logged as a warning (method,
path, client address; never the key): another app probing the API
should show up even when the access log is off (VAF_ACCESS_LOG).
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.vaf_exceptions import InvalidAPIKeyError, ProjectConfigError


# Starlette types every handler with Exception; each gets only its own class
async def invalid_api_key_handler(request: Request, exc: Exception) -> JSONResponse:
    client = request.client.host if request.client else "unknown client"
    logger.warning(f"Refused API request {request.method} {request.url.path} from {client}: {exc}")
    return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": str(exc)})


async def project_config_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(f"API request {request.method} {request.url.path}: {exc}")
    return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content={"detail": str(exc)})


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(InvalidAPIKeyError, invalid_api_key_handler)
    app.add_exception_handler(ProjectConfigError, project_config_handler)
