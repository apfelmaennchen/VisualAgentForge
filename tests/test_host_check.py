"""Requests to a name VAF is not known by are refused: a web page that
points its own name at 127.0.0.1 (DNS rebinding) must not drive the UI."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from visual_agent_forge.backend.core.host_check import HostCheck, allowed_hosts, request_host


def test_known_names():
    names = allowed_hosts("localhost", "http://localhost:8000", "https://vaf.example.com/")
    assert {"localhost", "127.0.0.1", "::1", "vaf.example.com"} <= names and "evil.example" not in names
    assert "192.168.1.20" in allowed_hosts("localhost, 192.168.1.20", "", "")
    # All interfaces: reached under names VAF cannot know
    assert allowed_hosts("::", "", "") is None and allowed_hosts("0.0.0.0", "", "") is None


@pytest.mark.parametrize("header, host", [
    (b"localhost:8000", "localhost"), (b"[::1]:8000", "::1"), (b"VAF.example.com", "vaf.example.com"),
    (b"127.0.0.1", "127.0.0.1"), (b"::1", "::1"),
])
def test_request_host(header, host):
    assert request_host([(b"host", header)]) == host


def test_foreign_names_get_400():
    inner = FastAPI()
    inner.get("/")(lambda: {"ok": True})
    app = HostCheck(inner, allowed_hosts("localhost", "", ""))

    async def get(host):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"http://{host}") as client:
            return (await client.get("/")).status_code

    assert [asyncio.run(get(h)) for h in ("localhost:8000", "127.0.0.1:8000", "evil.example:8000")] == [200, 200, 400]
