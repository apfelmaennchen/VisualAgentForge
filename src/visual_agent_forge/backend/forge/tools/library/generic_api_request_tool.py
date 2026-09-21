"""
Visual Agent Forge - Generic API Request Tool
=============================================
Provides a flexible, secure HTTP client wrapper for executing REST requests
with project-isolated API key resolution and session awareness.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Reviewed & Refactored
AI Provenance:  AI-Assisted
"""

import json
from typing import Annotated, Any, Optional

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_RESPONSE_CHAR_LIMIT = 50_000


@ollama_tool(
    name="generic_api_request",
    description=(
        "Executes generic HTTP requests (GET, POST, PUT, DELETE, PATCH) to external APIs. "
        "Allows safe loading of API keys from project settings without exposing secrets."
    ),
)
def generic_api_request(
    _project: ProjectContext,
    _session_id: str,  # Injected framework parameter (Session ID)
    url: Annotated[
        str, Field(description="Full target API URL (e.g., 'https://api.example.com/v1/data')")
    ],
    method: Annotated[
        str, Field(default="GET", description="HTTP method: GET, POST, PUT, DELETE, or PATCH")
    ] = "GET",
    api_key_env_var: Annotated[
        Optional[str],
        Field(
            default=None,
            description="Optional name of the environment variable holding the API key (e.g. 'OPENWEATHER_API_KEY')",
        ),
    ] = None,
    auth_location: Annotated[
        str,
        Field(
            default="bearer",
            description="Where to inject the API key: 'bearer' (Authorization header), 'header' (Custom header), or 'query' (URL parameter)",
        ),
    ] = "bearer",
    auth_key_name: Annotated[
        str,
        Field(
            default="Authorization",
            description="Header or parameter name if auth_location is 'header' or 'query' (e.g. 'X-API-Key' or 'api_key')",
        ),
    ] = "Authorization",
    params: Annotated[
        Optional[dict[str, Any]],
        Field(default=None, description="Optional dictionary of URL query parameters"),
    ] = None,
    headers: Annotated[
        Optional[dict[str, str]],
        Field(default=None, description="Optional dictionary of custom HTTP headers"),
    ] = None,
    json_body: Annotated[
        Optional[dict[str, Any]],
        Field(
            default=None,
            description="Optional JSON payload for POST, PUT, or PATCH requests",
        ),
    ] = None,
    timeout: Annotated[
        int, Field(default=10, description="Request timeout in seconds (1 to 30)")
    ] = 10,
) -> str:
    """Executes generic HTTP requests with optional env-based authentication."""
    # Convert and copy headers ensuring string key/value pairs
    req_headers = {str(k): str(v) for k, v in headers.items()} if headers else {}
    req_params = params.copy() if params else {}

    # Set default User-Agent if not explicitly specified
    if not any(k.lower() == "user-agent" for k in req_headers):
        req_headers["User-Agent"] = "VisualAgentForge/1.0 (Generic API Request Tool)"

    # 1. Retrieve API key strictly via ProjectContext
    if api_key_env_var:
        api_key = _project.get_env(api_key_env_var)
        if not api_key:
            return (
                f"Error: Environment variable '{api_key_env_var}' was not found in "
                "project configuration."
            )

        loc = auth_location.lower()
        if loc == "bearer":
            req_headers["Authorization"] = f"Bearer {api_key}"
        elif loc == "header":
            req_headers[auth_key_name] = api_key
        elif loc == "query":
            req_params[auth_key_name] = api_key
        else:
            return (
                f"Error: Unsupported auth_location '{auth_location}'. "
                "Must be 'bearer', 'header', or 'query'."
            )

    # 2. Validate HTTP method
    method_upper = method.upper()
    if method_upper not in ["GET", "POST", "PUT", "DELETE", "PATCH"]:
        return f"Error: Unsupported HTTP method '{method}'."

    # 3. Execute request with safety bounds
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

            # Parse response format
            try:
                parsed_data = response.json()
                output_text = json.dumps(parsed_data, indent=2, ensure_ascii=False)
            except ValueError:
                output_text = (
                    response.text
                    if response.text
                    else "Request succeeded with empty response body."
                )

            # Prevent context window flooding on large responses
            if len(output_text) > MAX_RESPONSE_CHAR_LIMIT:
                truncated_text = output_text[:MAX_RESPONSE_CHAR_LIMIT]
                return (
                    f"{truncated_text}\n\n"
                    f"⚠️ [Response truncated to {MAX_RESPONSE_CHAR_LIMIT:,} characters "
                    f"out of {len(output_text):,} total characters]"
                )

            return output_text

    except httpx.HTTPStatusError as err:
        return f"HTTP Error {err.response.status_code}: {err.response.text or str(err)}"
    except httpx.HTTPError as err:
        return f"API Request failed: {err!s}"
    except Exception as err:
        return f"Unexpected error during API request: {err!s}"