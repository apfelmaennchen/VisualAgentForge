"""The local FastFlowLM: one `flm serve` the router starts at the first
request for an flm model without url, stops on keep_alive 0, after an idle
time and with the router, and a model not installed refused with --pull."""

import asyncio
import json
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from vaf_router import __main__ as router_main
from vaf_router import local_flm
from vaf_router.config import ConfigError, parse
from vaf_router.local_flm import LocalFlm
from vaf_router.server import create_app

CONFIG = """
[flm]
port = 52999
options = ["--max-loaded-models", "2"]

[models.gemma4-npu]
kind = "flm"
model = "gemma4-mtp:e4b"
family = "gemma4"
"""

USAGE = {"prompt_tokens": 11, "completion_tokens": 2, "load_duration": 1.5,
         "prefill_duration_ttft": 0.5, "decoding_duration": 0.25}


class FakeProcess:
    def __init__(self, server):
        self.server = server
        self.running = True

    def tail(self, chars=1500):
        return "[FLM] error: no NPU found"

    async def stop(self):
        self.running = False
        self.server.up = False


class FakeFlm:
    """flm serve: up once started; its models and their installed flag."""

    def __init__(self, installed=True, dies=False):
        self.up = False
        self.starts: list[list[str]] = []
        self.installed = installed
        self.dies = dies
        self.process: FakeProcess | None = None

    async def start(self, args):
        self.starts.append(args)
        self.process = FakeProcess(self)
        if self.dies:
            self.process.running = False
        else:
            self.up = True
        return self.process

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not self.up:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "model": None})
        if path == "/v1/models/gemma4-mtp:e4b":
            return httpx.Response(200, json={"id": "gemma4-mtp:e4b", "installed": self.installed,
                                             "context_length": 32768, "capabilities": ["completion", "tools"]})
        if path == "/v1/chat/completions" and not json.loads(request.content).get("stream"):
            return httpx.Response(200, json={"choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": "Hi"}}], "usage": USAGE})
        if path == "/v1/chat/completions":
            events = [{"choices": [{"index": 0, "delta": {"content": "Hi"}, "finish_reason": "stop"}]},
                      {"choices": [], "usage": USAGE}]
            body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
            return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
        return httpx.Response(404, json={"error": "no"})


def app(fake, config=CONFIG):
    parsed = parse(config)
    transport = httpx.MockTransport(fake)
    client = httpx.AsyncClient(transport=transport)
    return TestClient(create_app(parsed, transport=transport,
                                 flm=LocalFlm(parsed.flm, client, starter=fake.start, poll=0.01)))


def chat(test_client):
    return test_client.post("/api/chat", json={"model": "gemma4-npu", "stream": False,
                                               "messages": [{"role": "user", "content": "hi"}]})


def test_a_model_without_url_is_served_by_the_local_flm():
    config = parse(CONFIG)
    route = config.routes["gemma4-npu"]
    assert route.local_flm and route.url == "http://127.0.0.1:52999" and config.flm_routes == [route]
    assert local_flm.serve_args(config.flm) == ["flm", "serve", "--port", "52999", "--max-loaded-models", "2"]
    with pytest.raises(ConfigError, match="without --port"):
        parse(CONFIG.replace('"2"]', '"2", "--port", "1"]'))


def test_the_first_request_starts_flm_serve_the_next_reuse_it():
    fake = FakeFlm()
    with app(fake) as test_client:
        first = chat(test_client)
        assert first.status_code == 200 and first.json()["message"]["content"] == "Hi"
        # the start and FastFlowLM's own load of the model, together
        assert first.json()["load_duration"] >= 1_500_000_000
        assert chat(test_client).status_code == 200
    assert len(fake.starts) == 1
    assert not fake.up  # stopped with the router


def test_keep_alive_0_stops_it_and_the_next_request_starts_it_again():
    fake = FakeFlm()
    with app(fake) as test_client:
        chat(test_client)
        unload = test_client.post("/api/generate", json={"model": "gemma4-npu", "keep_alive": 0})
        assert unload.json()["done_reason"] == "unload" and not fake.up
        assert chat(test_client).status_code == 200
    assert len(fake.starts) == 2


def test_show_starts_it_to_report_what_flm_says():
    with app(FakeFlm()) as test_client:
        show = test_client.post("/api/show", json={"model": "gemma4-npu"}).json()
    assert show["capabilities"] == ["completion", "tools"]
    assert show["model_info"]["gemma4.context_length"] == 32768


def test_a_model_not_installed_is_refused_with_how_to_pull_it():
    with app(FakeFlm(installed=False)) as test_client:
        answer = chat(test_client)
    assert answer.status_code == 503 and "vaf router --pull gemma4-npu" in answer.json()["error"]


def test_a_start_that_fails_says_what_flm_said():
    with app(FakeFlm(dies=True)) as test_client:
        answer = chat(test_client)
    assert answer.status_code == 503 and "no NPU found" in answer.json()["error"]


def test_it_is_stopped_after_the_idle_time():
    fake = FakeFlm()
    parsed = parse(CONFIG.replace("port = 52999", "port = 52999\nidle_stop = 60"))

    async def run():
        flm = LocalFlm(parsed.flm, httpx.AsyncClient(transport=httpx.MockTransport(fake)), starter=fake.start)
        lease = await flm.acquire(parsed.routes["gemma4-npu"])
        await lease.release()
        assert not await flm.stop_if_idle()
        flm.last_used -= 61
        assert await flm.stop_if_idle() and not fake.up

    asyncio.run(run())


def test_a_real_child_is_started_and_stopped():
    async def run():
        process = await local_flm.start_process([sys.executable, "-c", "import time; print('up', flush=True); "
                                                                       "time.sleep(60)"])
        await asyncio.sleep(0.5)
        assert process.running and "up" in process.tail()
        await process.stop()
        assert not process.running

    asyncio.run(run())


def test_pull_runs_flm_pull_only_for_a_local_flm_model():
    lines: list[str] = []
    calls: list[list[str]] = []

    def run(args):
        calls.append(args)
        return type("Done", (), {"returncode": 0})()

    config = parse(CONFIG)
    assert local_flm.pull(config.flm, config.routes["gemma4-npu"], lines.append, run)
    assert calls == [["flm", "pull", "gemma4-mtp:e4b"]] and "downloaded" in lines[-1]
    assert router_main.pull_model(config, "other", lines.append) == 2
    assert "gemma4-npu" in lines[-1]
