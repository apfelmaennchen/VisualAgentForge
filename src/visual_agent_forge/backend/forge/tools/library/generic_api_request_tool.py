"""
Visual Agent Forge - Generic API Request Tool
=============================================
Provides a flexible, secure HTTP client wrapper for executing REST requests
with environment-based API key resolution.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted (Generated via Gemini, refactored, tested and verified manually)
"""

import json
import os
from typing import Annotated, Any

import httpx
from dotenv import load_dotenv
from pydantic import Field

# Stellt sicher, dass Umgebungsvariablen aus der .env geladen werden
load_dotenv()

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool


@ollama_tool(
    name="generic_api_request",
    description=(
        "Executes generic HTTP requests (GET, POST, PUT, DELETE, PATCH) to external APIs. "
        "Allows safe loading of API keys from .env environment variables without exposing secrets."
    )
)
def generic_api_request(
    url: Annotated[str, Field(description="Full target API URL (e.g., 'https://api.example.com/v1/data')")],
    method: Annotated[str, Field(default="GET", description="HTTP method: GET, POST, PUT, DELETE, or PATCH")] = "GET",
    api_key_env_var: Annotated[str | None, Field(default=None, description="Optional name of the .env variable holding the API key (e.g. 'OPENWEATHER_API_KEY')")] = None,
    auth_location: Annotated[str, Field(default="bearer", description="Where to inject the API key: 'bearer' (Authorization header), 'header' (Custom header), or 'query' (URL parameter)")] = "bearer",
    auth_key_name: Annotated[str, Field(default="Authorization", description="Header or parameter name if auth_location is 'header' or 'query' (e.g. 'X-API-Key' or 'api_key')")] = "Authorization",
    params: Annotated[dict[str, Any] | None, Field(default=None, description="Optional dictionary of URL query parameters")] = None,
    headers: Annotated[dict[str, str] | None, Field(default=None, description="Optional dictionary of custom HTTP headers")] = None,
    json_body: Annotated[dict[str, Any] | None, Field(default=None, description="Optional JSON payload for POST, PUT, or PATCH requests")] = None,
    timeout: Annotated[int, Field(default=10, description="Request timeout in seconds (1 to 30)")] = 10
) -> str:
    """Execute generic HTTP requests with optional env-based authentication."""
    req_headers = headers.copy() if headers else {}
    req_params = params.copy() if params else {}

    # 1. API-Key sicher aus .env auslesen
    if api_key_env_var:
        api_key = os.getenv(api_key_env_var)
        if not api_key:
            return f"Error: Environment variable '{api_key_env_var}' was not found in .env file or system environment."

        loc = auth_location.lower()
        if loc == "bearer":
            req_headers["Authorization"] = f"Bearer {api_key}"
        elif loc == "header":
            req_headers[auth_key_name] = api_key
        elif loc == "query":
            req_params[auth_key_name] = api_key
        else:
            return f"Error: Unsupported auth_location '{auth_location}'. Must be 'bearer', 'header', or 'query'."

    # 2. HTTP-Methode prüfen
    method_upper = method.upper()
    if method_upper not in ["GET", "POST", "PUT", "DELETE", "PATCH"]:
        return f"Error: Unsupported HTTP method '{method}'."

    # 3. Request ausführen & Fehler behandeln
    timeout_sec = float(min(max(timeout, 1), 30))

    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            response = client.request(
                method=method_upper,
                url=url,
                params=req_params,
                headers=req_headers,
                json=json_body if method_upper in ["POST", "PUT", "PATCH"] else None,
            )

            response.raise_for_status()

            # Rückgabeformate behandeln (JSON bevorzugt, Fallback auf Plaintext)
            try:
                parsed_data = response.json()
                return json.dumps(parsed_data, indent=2, ensure_ascii=False)
            except ValueError:
                return response.text if response.text else "Request succeeded with empty response body."

    except httpx.HTTPStatusError as err:
        return f"HTTP Error {err.response.status_code}: {err.response.text or str(err)}"
    except httpx.HTTPError as err:
        return f"API Request failed: {err!s}"