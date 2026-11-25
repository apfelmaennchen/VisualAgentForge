"""
Visual Agent Forge - Host Check
===============================
Answers only requests addressed to a name this VAF is known by.

The UI has no login; listening on localhost keeps other computers out, but
not a web page in the user's own browser: a page on evil.example can point
its name at 127.0.0.1 (DNS rebinding), and the browser then treats
http://evil.example:8000 as the page's own site and lets its script use the
UI. Such requests still carry `Host: evil.example`, so they are refused
here, HTTP and WebSocket alike (the UI talks over a WebSocket).

Known names: localhost, 127.0.0.1 and ::1, the addresses of VAF_HOST, and
the hosts of VAF_API_URL and VAF_PUBLIC_URL (a tunnel or reverse proxy
passes the public name on). A VAF opened to the network with an address
for all interfaces ('::', '0.0.0.0') is reached under names VAF cannot
know; there whoever reaches it controls it anyway (see VAF_HOST), and every
name is accepted.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ipaddress
import urllib.parse
from typing import Any

from visual_agent_forge.config import settings

_LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1"}


def _host_of(url: str) -> str | None:
    return urllib.parse.urlsplit(url.strip()).hostname if url and url.strip() else None


def allowed_hosts(host_setting: str, api_url: str, public_url: str) -> set[str] | None:
    """The names requests may be addressed to; None: every name (VAF listens
    on all interfaces)."""
    names = set(_LOOPBACK_NAMES)
    for part in (host_setting or "localhost").split(","):
        name = part.strip().strip("[]").lower()
        if not name:
            continue
        try:
            if ipaddress.ip_address(name).is_unspecified:
                return None
        except ValueError:
            pass
        names.add(name)
    for url in (api_url, public_url):
        host = _host_of(url)
        if host:
            names.add(host.lower())
    return names


def configured_hosts() -> set[str] | None:
    return allowed_hosts(settings.HOST, settings.API_URL, settings.PUBLIC_URL)


def request_host(headers: list[tuple[bytes, bytes]]) -> str | None:
    """The host name of a Host header, without port and brackets."""
    for name, value in headers:
        if name.lower() == b"host":
            text = value.decode("latin-1").strip().lower()
            if text.startswith("["):  # [::1]:8000
                return text[1:text.find("]")] if "]" in text else None
            return text.rsplit(":", 1)[0] if text.count(":") == 1 else text
    return None


class HostCheck:
    """ASGI middleware: requests to an unknown name get 400 (a WebSocket is
    closed before it opens)."""

    def __init__(self, app: Any, allowed: set[str] | None) -> None:
        self.app = app
        self.allowed = allowed

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if self.allowed is None or scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        host = request_host(scope.get("headers") or [])
        if host in self.allowed:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = (f"VAF does not answer requests to '{host or '(no host)'}'. Open it as http://localhost "
                "(or the address in VAF_PUBLIC_URL).").encode()
        await send({"type": "http.response.start", "status": 400,
                    "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
