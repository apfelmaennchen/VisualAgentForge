"""
Visual Agent Forge - Generic API Request Tool
=============================================
HTTP requests (GET, POST, PUT, PATCH, DELETE) to REST APIs, optionally
with an API key from the project configuration.

API keys are bound to hosts: a key stored as ``MY_API_KEY`` is only sent
to the hosts listed in ``MY_API_KEY_HOSTS`` (comma-separated, subdomains
included) in the project's .env. Without that list the key is not used.
This keeps a prompt injection (e.g. text on a scraped web page) from
sending secrets such as the SMTP password to a server of its choice.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from typing import Annotated, Any

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.http_utils import (
    host_allowed,
    public_request_hooks,
    read_limited,
    split_hosts,
    validate_public_url,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
BODY_METHODS = ("POST", "PUT", "PATCH")
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_RESPONSE_CHARS = 50_000
MAX_ERROR_CHARS = 1_000
USER_AGENT = "VisualAgentForge/1.0 (Generic API Request Tool)"


def _api_key(project: ProjectContext, env_var: str, host: str) -> str:
    """The key stored in `env_var`, if `host` is listed in `<env_var>_HOSTS`."""
    hosts_var = f"{env_var}_HOSTS"
    hosts = split_hosts(project.get_env(hosts_var))
    if not hosts:
        raise PermissionError(
            f"The key '{env_var}' is not released for any host. Add "
            f"{hosts_var}=<host, e.g. api.example.com> to the project's .env."
        )
    if not host_allowed(host, hosts):
        raise PermissionError(
            f"The key '{env_var}' may only be sent to: {', '.join(hosts)} (not to '{host}')."
        )
    key = project.get_env(env_var)
    if not key:
        raise ValueError(f"'{env_var}' is not set in the project's .env.")
    return key


def _mask(text: str, secret: str | None) -> str:
    return text.replace(secret, "***") if secret else text


@ollama_tool(
    category=ToolCategory.WEB,
    name="generic_api_request",
    external_content=True,
    data_note='the response body: JSON is read as data (fields as the API gives them), other bodies as text',
    description=(
        "Sends an HTTP request (GET, POST, PUT, PATCH, DELETE) to a REST API and returns "
        "the response (JSON pretty-printed). An API key from the project configuration can "
        "be attached by naming its variable; it is only sent to the hosts configured for it. "
        "Requests other than GET are approved by a person first."
    ),
    requires_approval=lambda args: str(args.get("method") or "GET").upper() != "GET",
    approval_note="every method except GET",
    read_only=True,
)
def generic_api_request(
    _project: ProjectContext,
    url: Annotated[str, Field(description="Full URL, e.g. 'https://api.example.com/v1/data'")],
    method: Annotated[str, Field(default="GET", description="GET, POST, PUT, PATCH or DELETE")] = "GET",
    api_key_env_var: Annotated[
        str | None,
        Field(default=None, description="Name of the project variable holding the API key, e.g. 'OPENWEATHER_API_KEY'"),
    ] = None,
    auth_location: Annotated[
        str,
        Field(
            default="bearer",
            description="Where the key goes: 'bearer' (Authorization: Bearer), 'header' (custom header) or 'query' (URL parameter)",
        ),
    ] = "bearer",
    auth_key_name: Annotated[
        str,
        Field(default="Authorization", description="Header or parameter name for 'header'/'query', e.g. 'X-API-Key' or 'appid'"),
    ] = "Authorization",
    params: Annotated[
        dict[str, Any] | None, Field(default=None, description="URL query parameters")
    ] = None,
    headers: Annotated[
        dict[str, str] | None, Field(default=None, description="Additional HTTP headers")
    ] = None,
    json_body: Annotated[
        dict[str, Any] | list[Any] | None,
        Field(default=None, description="JSON body for POST, PUT or PATCH"),
    ] = None,
    timeout: Annotated[int, Field(default=10, description="Timeout in seconds (1 to 30)")] = 10,
) -> str:
    parsed = validate_public_url(url, _project)
    method_upper = str(method or "GET").upper()
    if method_upper not in METHODS:
        raise ValueError(f"Unsupported HTTP method '{method}'. Use one of: {', '.join(METHODS)}.")

    request_headers = {str(k): str(v) for k, v in (headers or {}).items()}
    if not any(k.lower() == "user-agent" for k in request_headers):
        request_headers["User-Agent"] = USER_AGENT
    request_params = dict(params or {})

    secret: str | None = None
    if api_key_env_var:
        secret = _api_key(_project, api_key_env_var.strip(), parsed.hostname or "")
        location = auth_location.lower()
        if location == "bearer":
            request_headers["Authorization"] = f"Bearer {secret}"
        elif location == "header":
            request_headers[auth_key_name] = secret
        elif location == "query":
            request_params[auth_key_name] = secret
        else:
            raise ValueError(f"Unsupported auth_location '{auth_location}': use 'bearer', 'header' or 'query'.")

    timeout_seconds = float(min(max(int(timeout or 10), 1), 30))
    # With a key attached, redirects are not followed: the key must not
    # travel to another host (httpx keeps custom headers and query
    # parameters on redirects).
    with httpx.Client(
        timeout=timeout_seconds,
        follow_redirects=secret is None,
        event_hooks=public_request_hooks(_project),
    ) as client, client.stream(
        method_upper,
        url,
        params=request_params,
        headers=request_headers,
        json=json_body if method_upper in BODY_METHODS else None,
    ) as response:
        body = read_limited(response.iter_bytes(), MAX_RESPONSE_BYTES, deadline_seconds=timeout_seconds * 3)
        status, reason = response.status_code, response.reason_phrase
        location_header = response.headers.get("Location")
        encoding = response.encoding or "utf-8"

    text = _mask(body.decode(encoding, errors="replace"), secret)
    if 300 <= status < 400 and secret is not None:
        raise ValueError(
            f"HTTP {status}: the API redirects to '{_mask(location_header or '?', secret)}'. "
            "Requests with an API key do not follow redirects; call the final URL directly."
        )
    if status >= 400:
        raise ValueError(f"HTTP {status} {reason}: {text[:MAX_ERROR_CHARS] or '(empty body)'}")

    if not text.strip():
        return f"HTTP {status}: request succeeded with an empty response body."
    try:
        output = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
    except ValueError:
        output = text
    if len(output) > MAX_RESPONSE_CHARS:
        output = (
            output[:MAX_RESPONSE_CHARS]
            + f"\n\n[Response truncated to {MAX_RESPONSE_CHARS:,} of {len(output):,} characters]"
        )
    return output
