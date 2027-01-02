"""The router with FastFlowLM (kind flm): context and capabilities from
/v1/models/{id}, its times from usage, its names for some fields. The
usage chunk and the model record are real answers of `flm serve` with
gemma4-mtp:e4b (2027-01-01); the tool-call stream is the shape its docs
show."""

import json

import httpx
import ollama
import pytest
from fastapi.testclient import TestClient

from vaf_router import __main__ as router_main
from vaf_router.config import ConfigError, parse
from vaf_router.server import create_app

CONFIG = """
[models.gemma4-npu]
url = "http://127.0.0.1:52625"
kind = "flm"
model = "gemma4-mtp:e4b"
family = "gemma4"
"""

RECORD = {"architecture": {"input_modalities": ["text", "image", "audio"], "output_modalities": ["text"]},
          "backend": "flm", "capabilities": ["completion", "tools", "vision", "audio", "thinking"],
          "context_length": 32768, "created": 1798843070, "device": "npu", "id": "gemma4-mtp:e4b",
          "installed": True, "object": "model", "owned_by": "FastFlowLM",
          "supported_parameters": ["tools", "tool_choice", "reasoning"]}

USAGE = {"prompt_tokens": 11, "prompt_tokens_details": {"cached_tokens": 0}, "completion_tokens": 11,
         "total_tokens": 22, "active_kv_tokens": 21, "max_kv_token_capacity": 32768,
         "kv_token_occupancy_rate_percentage": 0.0640869140625, "load_duration": 1.8799e-05,
         "prefill_duration_ttft": 0.608355968, "decoding_duration": 0.364722,
         "prefill_speed_tps": 18.081519009607216, "decoding_speed_tps": 30.159957447041858}


def chunk(delta, finish=None, usage=None, choices=True):
    return {"id": "chatcmpl-1", "object": "chat.completion.chunk", "model": "gemma4-mtp:e4b",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if choices else [],
            "usage": usage}


def sse(*events):
    return ("".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n").encode()


class FLM:
    def __init__(self, events):
        self.events = events
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models/gemma4-mtp:e4b":
            return httpx.Response(200, json=RECORD)
        if request.url.path == "/v1/chat/completions":
            self.bodies.append(json.loads(request.content))
            return httpx.Response(200, content=sse(*self.events), headers={"content-type": "text/event-stream"})
        return httpx.Response(404, json={"error": "no"})


def router(flm):
    return TestClient(create_app(parse(CONFIG), transport=httpx.MockTransport(flm)))


def client(test_client):
    return ollama.Client(host="http://testserver", transport=test_client._transport)


def test_flm_needs_a_model_name_and_asks_for_capabilities_itself():
    route = parse(CONFIG).routes["gemma4-npu"]
    assert route.kind == "flm" and route.capabilities == ()
    with pytest.raises(ConfigError, match="kind flm"):
        parse('[models.a]\nurl = "http://127.0.0.1:52625"\nkind = "flm"\n')


def test_its_times_and_the_whole_prompt_reach_the_telemetry():
    flm = FLM([chunk({"role": "assistant", "content": "Hi"}), chunk({"content": " there"}),
               chunk({"content": None}, "stop"), chunk({}, usage=USAGE, choices=False)])
    chunks = list(client(router(flm)).chat(model="gemma4-npu", messages=[{"role": "user", "content": "Say hi"}],
                                           stream=True, options={"num_ctx": 32768, "repeat_penalty": 1.1}))
    assert "".join(c.message.content or "" for c in chunks) == "Hi there"
    last = chunks[-1]
    assert (last.prompt_eval_count, last.eval_count) == (11, 11)
    assert last.prompt_eval_duration == 608_355_968 and last.eval_duration == 364_722_000
    assert last.load_duration == 18_799
    body = flm.bodies[-1]
    assert body["model"] == "gemma4-mtp:e4b" and body["repetition_penalty"] == 1.1 and "repeat_penalty" not in body
    assert body["stream_options"] == {"include_usage": True}


def test_a_tool_call_in_pieces_arrives_whole():
    flm = FLM([chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": "call_a", "type": "function",
                                                           "function": {"name": "get_current_datetime",
                                                                        "arguments": ""}}]}),
               chunk({"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]}),
               chunk({"content": None}, "tool_calls"), chunk({}, usage=USAGE, choices=False)])
    tools = [{"type": "function", "function": {"name": "get_current_datetime", "description": "Now",
                                               "parameters": {"type": "object", "properties": {}}}}]
    chunks = list(client(router(flm)).chat(model="gemma4-npu", messages=[{"role": "user", "content": "Day?"}],
                                           tools=tools, stream=True))
    calls = [c for c in chunks if c.message.tool_calls]
    assert len(calls) == 1 and calls[0].message.tool_calls[0].function.name == "get_current_datetime"


def test_num_ctx_is_checked_against_its_context_and_stop_is_refused():
    test_client = router(FLM([]))
    too_big = test_client.post("/api/chat", json={"model": "gemma4-npu", "messages": [], "stream": False,
                                                  "options": {"num_ctx": 65536}})
    assert too_big.status_code == 400 and "(32768 tokens" in too_big.json()["error"]
    stop = test_client.post("/api/chat", json={"model": "gemma4-npu", "messages": [], "stream": False,
                                               "options": {"stop": ["\n"]}})
    assert stop.status_code == 400 and "not applied by FastFlowLM" in stop.json()["error"]


def test_show_reports_what_flm_says_of_the_model():
    show = router(FLM([])).post("/api/show", json={"model": "gemma4-npu"}).json()
    assert show["capabilities"] == ["completion", "tools", "vision", "audio", "thinking"]
    assert show["model_info"]["gemma4.context_length"] == 32768


def test_check_names_device_context_and_whether_it_is_installed(monkeypatch):
    lines: list[str] = []

    class Client:
        def __init__(self, **_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def get(self, url, headers=None):
            if url.endswith("/api/version"):
                return httpx.Response(200, json={"version": "0.40.26"})
            return httpx.Response(200, json={**RECORD, "installed": "npu-missing" not in url})

    monkeypatch.setattr(router_main.httpx, "Client", Client)
    assert router_main.check(parse(CONFIG), lines.append)
    assert "gemma4-mtp:e4b on the npu, context 32768, installed" in lines[1]
    missing = parse(CONFIG.replace('model = "gemma4-mtp:e4b"', 'model = "npu-missing"'))
    assert not router_main.check(missing, lines.append)
    assert "NOT installed (flm pull)" in lines[-1]
