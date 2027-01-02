"""The router's status path for VAF's dashboard: its servers, the local
Gufo's and FastFlowLM's versions and what runs; VAF's backend reads it,
the dashboard writes one line per server."""

import asyncio

import httpx
from fastapi.testclient import TestClient

from vaf_router import status as router_status_module
from vaf_router.config import parse
from vaf_router.server import create_app
from visual_agent_forge.backend.services import router_status
from visual_agent_forge.frontend.components import dashboard_router
from visual_agent_forge.schemas.dashboard import OllamaStatus, RouterLocal, RouterStatus

CONFIG = """
listen = "127.0.0.1:11435"

[models.qwen4-gufo]
kind = "gufo"
gufo_model = "qwen4-35b-a3b-q4"

[models.gemma4-npu]
kind = "flm"
model = "gemma4-mtp:e4b"

[models.gpu-box]
url = "http://gpu-box:8081"
kind = "llama-server"
"""


async def versions(args):
    if args[:3] == ["podman", "image", "inspect"]:
        return 0, "0.45.0\n"
    if args[1:] == ["version"]:
        return 0, "FLM v1.0.18\n"
    return 127, "not found"


def test_the_status_names_its_servers_and_the_local_versions(monkeypatch):
    monkeypatch.setattr(router_status_module, "run_command", versions)
    with TestClient(create_app(parse(CONFIG), transport=httpx.MockTransport(lambda r: httpx.Response(404)))) as c:
        answer = c.get("/vaf-router/status").json()
    assert answer["listen"] == "http://127.0.0.1:11435" and answer["ollama"] == "http://localhost:11434"
    assert answer["gufo"]["version"] == "0.45.0" and answer["gufo"]["models"] == ["qwen4-gufo"]
    assert answer["gufo"]["running"] is None
    assert answer["flm"]["version"] == "1.0.18" and answer["flm"]["running"] is False
    assert answer["servers"] == [{"name": "gpu-box", "kind": "llama-server", "url": "http://gpu-box:8081",
                                  "model": ""}]
    RouterStatus.model_validate(answer)  # what VAF's backend reads


def test_versions_not_known_are_none():
    async def silent(args):
        return 0, "no number here"

    assert asyncio.run(router_status_module.gufo_version("image", silent)) is None
    assert asyncio.run(router_status_module.flm_version("flm", silent)) is None


def test_the_backend_reads_a_router_and_none_from_a_plain_ollama():
    body = {"listen": "http://127.0.0.1:11435", "file": "/x/router.toml", "ollama": "http://localhost:11434",
            "gufo": None, "flm": None, "servers": []}

    def fetch(handler):
        return asyncio.run(router_status.fetch(httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    assert fetch(lambda r: httpx.Response(200, json=body)).listen == "http://127.0.0.1:11435"
    assert fetch(lambda r: httpx.Response(404, json={"error": "not found"})) is None
    assert fetch(lambda r: httpx.Response(200, text="not json")) is None


def test_the_dashboard_line_of_a_local_server():
    running = RouterLocal(version="0.45.0", url="http://127.0.0.1:8090", models=["qwen4-gufo"],
                          running="qwen4-gufo", context=32768, stops_in=700)
    assert dashboard_router.local_line("Gufo", running) == \
        "Gufo 0.45.0 (local) · running qwen4-gufo, context 32,768 · stops in 12 min"
    idle = RouterLocal(url="http://127.0.0.1:52625", models=["gemma4-npu"], running=False)
    assert dashboard_router.local_line("FastFlowLM", idle) == \
        "FastFlowLM version unknown (local) · started on demand"

    lines: list[str] = []
    status = RouterStatus(listen="http://127.0.0.1:11435", file="router.toml", ollama="http://localhost:11434",
                          gufo=running, flm=idle)
    dashboard_router.render(status, OllamaStatus(url="http://127.0.0.1:11435", reachable=True, version="0.40.26"),
                            lambda icon, text, tooltip=None, color="": lines.append(text))
    assert lines[:2] == ["VAF Router at http://127.0.0.1:11435",
                         "Ollama 0.40.26 at http://localhost:11434 · every other model"]
    assert len(lines) == 4
