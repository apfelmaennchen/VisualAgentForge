"""
Visual Agent Forge - HTTP Helpers for Tools
===========================================
Shared checks for tools that call URLs chosen by the LLM: allowed schemes,
host binding of secrets, and reading responses with a size limit.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import time
import urllib.parse
from collections.abc import Iterable, Iterator

ALLOWED_SCHEMES = ("http", "https")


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
