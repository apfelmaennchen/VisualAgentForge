"""
Visual Agent Forge - HTTP Helpers for Tools
===========================================
Shared checks for tools that call URLs chosen by the LLM: allowed schemes,
public hosts only, host binding of secrets, and reading responses with a
size limit.

Public hosts only: a prompt injection (e.g. text on a scraped page) must not
make an agent call this machine (the VAF API on localhost), the router or
other devices on the local network. Hosts are resolved and every address
must be public; each request is checked, redirects included. A project can
allow local services with ALLOW_PRIVATE_HOSTS=<host, host> in its .env.
(A DNS server that answers differently for the check and the request is
not covered; this is a guard against injected URLs, not a sandbox.)

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ipaddress
import socket
import time
import urllib.parse
from collections.abc import Callable, Iterable, Iterator
from typing import Any

ALLOWED_SCHEMES = ("http", "https")
PRIVATE_HOSTS_SETTING = "ALLOW_PRIVATE_HOSTS"


def validate_url(url: str) -> urllib.parse.SplitResult:
    """Parses an http(s) URL with a host; raises ValueError otherwise."""
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError(f"Only http and https URLs are allowed, got '{url}'.")
    if not parsed.hostname:
        raise ValueError(f"URL '{url}' has no host.")
    return parsed


def host_allowed(host: str, patterns: Iterable[str]) -> bool:
    """True if `host` equals a pattern or is a subdomain of it
    ("example.com" also allows "api.example.com"; "*.example.com" only
    subdomains)."""
    host = host.lower().rstrip(".")
    for raw in patterns:
        pattern = raw.strip().lower().rstrip(".")
        if not pattern:
            continue
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]):
                return True
        elif host == pattern or host.endswith("." + pattern):
            return True
    return False


def split_hosts(value: str | None) -> list[str]:
    """"a.com, b.org" -> ["a.com", "b.org"]"""
    return [part.strip() for part in (value or "").replace(";", ",").split(",") if part.strip()]


class ResponseTooLarge(ValueError):
    pass


def read_limited(
    chunks: Iterator[bytes], max_bytes: int, deadline_seconds: float | None = None
) -> bytes:
    """Collects streamed chunks; raises ResponseTooLarge above max_bytes and
    TimeoutError when the whole transfer takes longer than the deadline
    (a slow server must not block a tool call for minutes)."""
    started = time.monotonic()
    data = bytearray()
    for chunk in chunks:
        data.extend(chunk)
        if len(data) > max_bytes:
            raise ResponseTooLarge(f"Response exceeds the limit of {format_size(max_bytes)}.")
        if deadline_seconds is not None and time.monotonic() - started > deadline_seconds:
            raise TimeoutError(f"Transfer took longer than {deadline_seconds:g} s.")
    return bytes(data)


def format_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} bytes"


def content_length(headers: object) -> int | None:
    """Content-Length as int, None if missing or malformed."""
    try:
        value = headers.get("Content-Length")  # type: ignore[attr-defined]
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _resolve(host: str) -> list[str]:
    """IP addresses of `host`; empty if it cannot be resolved (the request
    then fails on its own)."""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return []
    return [str(info[4][0]) for info in infos]


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop IPv6 zone ids
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def check_public_host(host: str, allowed: Iterable[str] = ()) -> None:
    """Raises PermissionError if `host` is (or resolves to) a loopback,
    private, link-local or otherwise non-public address, unless it is
    listed in `allowed`."""
    host = (host or "").strip("[]").lower().rstrip(".")
    if host_allowed(host, allowed):
        return
    try:
        addresses = [str(ipaddress.ip_address(host.split("%", 1)[0]))]
    except ValueError:
        addresses = _resolve(host)
    for address in addresses:
        if not is_public_address(address):
            raise PermissionError(
                f"'{host}' is a local or private address ({address}). Web tools only reach "
                f"public hosts; to allow it, add {PRIVATE_HOSTS_SETTING}={host} to the "
                "project's .env."
            )


def private_hosts_allowed(project: Any) -> list[str]:
    return split_hosts(project.get_env(PRIVATE_HOSTS_SETTING)) if project is not None else []


def validate_public_url(url: str, project: Any = None) -> urllib.parse.SplitResult:
    """validate_url + check_public_host with the project's allow list."""
    parsed = validate_url(url)
    check_public_host(parsed.hostname or "", private_hosts_allowed(project))
    return parsed


def public_request_hooks(project: Any = None) -> dict[str, list[Callable[[Any], None]]]:
    """httpx event hooks that check every request, redirects included:
    httpx.Client(event_hooks=public_request_hooks(project))"""
    allowed = private_hosts_allowed(project)

    def check(request: Any) -> None:
        if request.url.scheme not in ALLOWED_SCHEMES:
            raise ValueError(f"Only http and https URLs are allowed, got '{request.url}'.")
        check_public_host(request.url.host, allowed)

    return {"request": [check]}
