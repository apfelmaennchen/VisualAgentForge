"""The router (src/vaf_router): Ollama's API in front of OpenAI servers.
The servers behind it are faked with httpx.MockTransport in the shapes
llama-server's and Gufo's docs give; the client side is the ollama
library VAF uses."""

import json

import httpx
import ollama
import pytest
from fastapi.testclient import TestClient

from vaf_router import from_openai, to_openai
from vaf_router.config import ConfigError, parse
from vaf_router.server import create_app

CONFIG = """
listen = "127.0.0.1:11435"
ollama = "http://ollama-box:11434"

[models.qwen4-gufo]
url = "http://gpu-box:8081"
kind = "gufo"
family = "qwen35"
capabilities = ["completion", "tools", "thinking"]

[models.cloud]
url = "https://api.example.com"
kind = "openai"
model = "big-model"
context = 128000
api_key_env = "ROUTER_TEST_KEY"

[models.other-gemma]
url = "http://second-ollama:11434"
kind = "ollama"
model = "gemma4:12b"
"""

TOOLS = [{"type": "function", "function": {"name": "get_current_datetime", "description": "Current date",
                                           "parameters": {"type": "object", "properties": {}}}},
         {"type": "function", "function": {"name": "read_file", "description": "Read a file",
                                           "parameters": {"type": "object",
                                                          "properties": {"file_path": {"type": "string"}}}}}]


def sse(*events) -> bytes:
    lines = [f"data: {json.dumps(e)}\n\n" for e in events]
    return (": heartbeat\n\n" + "".join(lines) + "data: [DONE]\n\n").encode()


def delta(**fields):
    return {"choices": [{"index": 0, "delta": fields, "finish_reason": None}]}


def finish(reason, **extra):
    return {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}], **extra}


class Backends:
    """The servers behind the router: records what reached them."""

    def __init__(self, chat_events=None):
        self.requests: list[httpx.Request] = []
        self.chat_events = chat_events or []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "gpu-box" and path == "/props":
            return httpx.Response(200, json={"default_generation_settings": {"n_ctx": 32768}})
        if path == "/v1/chat/completions":
            return httpx.Response(200, content=sse(*self.chat_events),
                                  headers={"content-type": "text/event-stream"})
        if path == "/v1/embeddings":
            return httpx.Response(200, json={"data": [{"index": 1, "embedding": [0.0, 1.0]},
                                                      {"index": 0, "embedding": [1.0, 0.0]}],
                                             "usage": {"prompt_tokens": 7}})
        if host == "ollama-box" and path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma4:12b", "model": "gemma4:12b"},
                                                        {"name": "qwen4-gufo:latest", "model": "x"}]})
        if host == "second-ollama" and path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma4:12b", "size": 7}]})
        if path.startswith("/api/"):
            return httpx.Response(200, json={"host": host, "path": path,
                                             "body": json.loads(request.content or b"{}")})
        return httpx.Response(404, text="no such path")

    def last(self, path):
        return next(r for r in reversed(self.requests) if r.url.path == path)


def router(backends):
    return TestClient(create_app(parse(CONFIG), transport=httpx.MockTransport(backends)))


def ollama_client(test_client):
    # The ollama library through the router, as VAF calls it
    return ollama.Client(host="http://testserver", transport=test_client._transport)


# --- the file -------------------------------------------------------------------

def test_config_reads_routes_and_refuses_mistakes():
    config = parse(CONFIG)
    assert config.route("qwen4-gufo:latest").kind == "gufo"
    assert config.route("gemma4:12b") is None  # goes to Ollama
    assert config.routes["other-gemma"].upstream_model() == "gemma4:12b"
    assert config.routes["qwen4-gufo"].upstream_model() == ""  # Gufo's only model
    bad = {
        'listen = "nowhere"': "host:port",
        '[models.x]\nurl = "http://a:1"\nkind = "vllm"': "kind 'vllm' is unknown",
        '[models.x]\nurl = "http://a:1"\nkind = "openai"': "needs model and context",
        '[models.x]\nurl = "gpu-box"\nkind = "gufo"': "no http(s) URL",
        '[models.x]\nurl = "http://a:1"\nkind = "gufo"\nkey = "x"': "unknown keys ['key']",
        'ollama = "http://127.0.0.1:11435"': "the router's own address",
        'port = 3': "unknown keys ['port']",
    }
    for text, message in bad.items():
        with pytest.raises(ConfigError, match=message.replace("(", r"\(").replace(")", r"\)")
                           .replace("[", r"\[").replace("]", r"\]")):
            parse(text)


def test_a_key_comes_from_the_environment_and_a_missing_one_is_named(monkeypatch):
    route = parse(CONFIG).routes["cloud"]
    monkeypatch.delenv("ROUTER_TEST_KEY", raising=False)
    with pytest.raises(ConfigError, match="ROUTER_TEST_KEY"):
        route.headers()
    monkeypatch.setenv("ROUTER_TEST_KEY", "sk-secret")
    assert route.headers() == {"Authorization": "Bearer sk-secret"}


# --- requests -------------------------------------------------------------------

def test_a_history_gets_call_ids_paired_by_name_and_order():
    history = [
        {"role": "system", "content": "You help."},
        {"role": "user", "content": "Look", "images": ["iVBORw0KGgoAAAANSUhEUgAA"]},
        {"role": "assistant", "content": "", "thinking": "two calls",
         "tool_calls": [{"function": {"name": "read_file", "arguments": {"file_path": "a.md"}}},
                        {"function": {"name": "get_current_datetime", "arguments": {}}}]},
        {"role": "tool", "tool_name": "get_current_datetime", "content": "Friday"},
        {"role": "tool", "tool_name": "read_file", "content": "text of a.md"},
        {"role": "assistant", "content": "Done."},
    ]
    out = to_openai.messages(history)
    assert out[1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR")
    calls = out[2]["tool_calls"]
    assert out[2]["reasoning_content"] == "two calls"
    assert calls[0]["function"] == {"name": "read_file", "arguments": '{"file_path": "a.md"}'}
    assert out[3] == {"role": "tool", "tool_call_id": calls[1]["id"], "content": "Friday"}
    assert out[4]["tool_call_id"] == calls[0]["id"]
    assert len({c["id"] for c in calls}) == 2
    assert "reasoning_content" not in to_openai.messages(history, thinking=False)[2]  # a cloud server


def test_options_map_or_are_refused():
    body = {"model": "m", "messages": [], "stream": True, "think": "low", "format": {"type": "object"},
            "options": {"temperature": 0.2, "num_predict": 100, "num_ctx": 32768, "num_gpu": 99, "seed": 1}}
    out = to_openai.chat(body, "", 32768)
    assert "model" not in out  # Gufo serves one model
    assert out["stream_options"] == {"include_usage": True}
    assert (out["temperature"], out["max_tokens"], out["seed"], out["reasoning_effort"]) == (0.2, 100, 1, "low")
    assert out["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert "num_gpu" not in out and "num_ctx" not in out
    assert to_openai.chat({"messages": [], "think": False}, "m", None)["reasoning_effort"] == "none"
    with pytest.raises(to_openai.RequestError, match="more than this server's context"):
        to_openai.chat({"messages": [], "options": {"num_ctx": 65536}}, "", 32768)
    with pytest.raises(to_openai.RequestError, match="mirostat"):
        to_openai.chat({"messages": [], "options": {"mirostat": 2}}, "", None)
    with pytest.raises(to_openai.RequestError, match="logprobs"):
        to_openai.chat({"messages": [], "logprobs": True}, "", None)


# --- answers --------------------------------------------------------------------

def test_a_stream_passes_text_at_once_and_calls_whole():
    translator = from_openai.StreamTranslator(model="qwen4-gufo", offered={"read_file"})
    out = translator.feed(delta(reasoning_content="I should read"))
    assert out[0]["message"] == {"role": "assistant", "content": "", "thinking": "I should read"}
    assert translator.feed(delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "read_file",
                                                                                   "arguments": '{"file_'}}])) == []
    assert translator.feed(delta(tool_calls=[{"index": 0, "function": {"arguments": 'path": "a.md"}'}}])) == []
    calls = translator.feed(finish("tool_calls"))
    assert calls[0]["message"]["tool_calls"] == [{"function": {"name": "read_file",
                                                               "arguments": {"file_path": "a.md"}}}]
    translator.feed({"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 9},
                     "timings": {"prompt_n": 40, "cache_n": 6000, "prompt_ms": 20.0,
                                 "predicted_n": 9, "predicted_ms": 60.0}})
    last = translator.finish()[-1]
    assert last["done"] and last["done_reason"] == "stop"
    # The whole prompt, cache included: what a client counts its context by
    assert (last["prompt_eval_count"], last["eval_count"]) == (6040, 9)
    assert (last["prompt_eval_duration"], last["eval_duration"]) == (20_000_000, 60_000_000)


def test_without_timings_usage_counts_and_no_times_are_made_up():
    translator = from_openai.StreamTranslator(model="cloud")
    translator.feed(delta(content="Hi"))
    translator.feed(finish("length", usage={"prompt_tokens": 12, "completion_tokens": 3}))
    last = translator.finish()[-1]
    assert (last["prompt_eval_count"], last["eval_count"], last["done_reason"]) == (12, 3, "length")
    assert "eval_duration" not in last and "prompt_eval_duration" not in last


def test_an_invented_tool_or_bad_arguments_give_ollamas_errors():
    with pytest.raises(from_openai.ModelOutputError, match="tool 'calculate' not found"):
        from_openai.parse_calls([{"function": {"name": "calculate", "arguments": "{}"}}], {"calculator"})
    with pytest.raises(from_openai.ModelOutputError, match='invalid arguments in call to tool "calculator"'):
        from_openai.parse_calls([{"function": {"name": "calculator", "arguments": "{'x': 1}"}}], {"calculator"})


# --- the server -----------------------------------------------------------------

def test_the_ollama_library_streams_through_the_router_with_tools():
    backends = Backends([delta(reasoning_content="The date"), delta(content="It is "), delta(content="Friday."),
                         finish("stop"), {"choices": [], "usage": {"prompt_tokens": 80, "completion_tokens": 4},
                                          "timings": {"prompt_n": 80, "cache_n": 0, "prompt_ms": 30,
                                                      "predicted_n": 4, "predicted_ms": 40}}])
    with router(backends) as test_client:
        chunks = list(ollama_client(test_client).chat(
            model="qwen4-gufo", messages=[{"role": "user", "content": "Which day?"}], tools=TOOLS, stream=True,
            think=True, options={"num_ctx": 32768, "num_gpu": 99}))
    sent = json.loads(backends.last("/v1/chat/completions").content)
    assert sent["tools"] == TOOLS and sent["stream"] and "model" not in sent
    assert [c.message.thinking for c in chunks if c.message.thinking] == ["The date"]
    assert "".join(c.message.content or "" for c in chunks) == "It is Friday."
    assert len(chunks) == 4  # streamed piece by piece, not in one block at the end
    assert chunks[-1].done and chunks[-1].prompt_eval_count == 80 and chunks[-1].eval_count == 4


def test_a_tool_call_arrives_whole_and_an_invented_one_as_ollamas_error():
    call = [delta(tool_calls=[{"index": 0, "id": "x", "function": {"name": "get_current_datetime",
                                                                   "arguments": ""}}]), finish("tool_calls")]
    with router(Backends(call)) as test_client:
        chunks = list(ollama_client(test_client).chat(
            model="qwen4-gufo", messages=[{"role": "user", "content": "day?"}], tools=TOOLS, stream=True))
    calls = [c.message.tool_calls for c in chunks if c.message.tool_calls]
    assert calls[0][0].function.name == "get_current_datetime" and calls[0][0].function.arguments == {}
    invented = [delta(tool_calls=[{"index": 0, "function": {"name": "calculate", "arguments": "{}"}}]),
                finish("tool_calls")]
    with router(Backends(invented)) as test_client:
        with pytest.raises(ollama.ResponseError, match="tool 'calculate' not found"):
            list(ollama_client(test_client).chat(
                model="qwen4-gufo", messages=[{"role": "user", "content": "x"}], tools=TOOLS, stream=True))


def test_a_num_ctx_above_the_servers_context_is_refused():
    with router(Backends()) as test_client:
        with pytest.raises(ollama.ResponseError, match="more than this server's context"):
            list(ollama_client(test_client).chat(model="qwen4-gufo", messages=[], stream=True,
                                                 options={"num_ctx": 65536}))


def test_other_models_go_to_ollama_unchanged_and_an_ollama_route_is_renamed():
    backends = Backends()
    with router(backends) as test_client:
        test_client.post("/api/show", json={"model": "gemma4:12b"})
        assert backends.last("/api/show").url.host == "ollama-box"
        test_client.post("/api/show", json={"model": "other-gemma"})
        request = backends.last("/api/show")
        assert request.url.host == "second-ollama" and json.loads(request.content)["model"] == "gemma4:12b"
        assert test_client.get("/api/version").json()["host"] == "ollama-box"


def test_tags_list_ollamas_models_and_the_routed_ones():
    with router(Backends()) as test_client:
        names = [m["name"] for m in test_client.get("/api/tags").json()["models"]]
    # Ollama's own 'qwen4-gufo' is hidden: requests for the name go to the route
    assert names == ["gemma4:12b", "qwen4-gufo", "cloud", "other-gemma"]  # as in the file: agents name them so


def test_show_reports_family_capabilities_and_the_servers_context():
    with router(Backends()) as test_client:
        shown = ollama_client(test_client).show("qwen4-gufo")
    assert shown.details.family == "qwen35"
    assert shown.modelinfo["qwen35.context_length"] == 32768
    assert list(shown.capabilities) == ["completion", "tools", "thinking"]


def test_embeddings_are_translated_in_order(monkeypatch):
    monkeypatch.setenv("ROUTER_TEST_KEY", "sk-secret")
    backends = Backends()
    with router(backends) as test_client:
        answer = ollama_client(test_client).embed(model="cloud", input=["a", "b"])
    request = backends.last("/v1/embeddings")
    assert request.headers["authorization"] == "Bearer sk-secret"
    assert json.loads(request.content) == {"input": ["a", "b"], "model": "big-model"}
    assert answer.embeddings == [[1.0, 0.0], [0.0, 1.0]]


def test_an_unreachable_server_is_named_and_a_missing_key_never_sent(monkeypatch):
    def down(request):
        raise httpx.ConnectError("connection refused", request=request)

    monkeypatch.delenv("ROUTER_TEST_KEY", raising=False)
    with TestClient(create_app(parse(CONFIG), transport=httpx.MockTransport(down))) as test_client:
        client = ollama_client(test_client)
        with pytest.raises(ollama.ResponseError, match=r"qwen4-gufo \(http://gpu-box:8081\): not reachable"):
            list(client.chat(model="qwen4-gufo", messages=[], stream=True))
        with pytest.raises(ollama.ResponseError, match="ROUTER_TEST_KEY"):
            list(client.chat(model="cloud", messages=[], stream=True))


def test_gufo_loading_says_how_far_it_is():
    def loading(request):
        if request.url.path == "/props":
            return httpx.Response(503, json={})
        return httpx.Response(503, json={"error": {"message": "Loading model", "code": "loading"},
                                         "progress": 0.05, "message": "Loading weights"})

    with TestClient(create_app(parse(CONFIG), transport=httpx.MockTransport(loading))) as test_client:
        with pytest.raises(ollama.ResponseError, match=r"Loading model: Loading weights \(5%\)"):
            list(ollama_client(test_client).chat(model="qwen4-gufo", messages=[], stream=True))


def test_other_paths_of_a_translated_model_are_refused():
    with router(Backends()) as test_client:
        answer = test_client.post("/api/generate", json={"model": "qwen4-gufo", "keep_alive": 0})
    assert answer.status_code == 400 and "not available for it" in answer.json()["error"]


# --- starting it ----------------------------------------------------------------

def test_check_names_each_server_and_fails_for_one_not_reachable(tmp_path, capsys):
    from vaf_router.__main__ import main

    path = tmp_path / "router.toml"
    path.write_text('ollama = "http://127.0.0.1:9"\n[models.x]\nurl = "http://127.0.0.1:9"\nkind = "gufo"\n')
    assert main([str(path), "--check"]) == 1
    out = capsys.readouterr().out
    assert "✘ (Ollama, every other model)" in out and "✘ x" in out and "http://127.0.0.1:9" in out
    path.write_text('kind = "gufo"\n')
    assert main([str(path), "--check"]) == 2
    assert "unknown keys ['kind']" in capsys.readouterr().err


def test_vaf_starts_no_router_without_the_setting_and_stops_at_a_wrong_file(monkeypatch, tmp_path, capsys):
    from visual_agent_forge import launcher
    from visual_agent_forge.config import settings

    monkeypatch.setattr(settings, "ROUTER_CONFIG", "")
    assert launcher.start_router() is None
    path = tmp_path / "router.toml"
    path.write_text('listen = "nowhere"\n')
    monkeypatch.setattr(settings, "ROUTER_CONFIG", str(path))
    with pytest.raises(SystemExit):
        launcher.start_router()
    assert "VAF_ROUTER_CONFIG" in capsys.readouterr().err


def test_vaf_router_command_passes_the_file(monkeypatch, tmp_path):
    from visual_agent_forge import cli_router
    from visual_agent_forge.config import settings

    monkeypatch.setattr(settings, "ROUTER_CONFIG", "")
    monkeypatch.setattr(settings, "DIR", tmp_path)
    assert cli_router.router_file() == tmp_path / "router.toml"
    assert cli_router.router_command(tmp_path / "r.toml", check=True)[-3:] == ["vaf_router", str(tmp_path / "r.toml"),
                                                                              "--check"]


def test_a_name_neither_ollama_nor_the_file_knows_names_the_file():
    def backends(request):
        return httpx.Response(404, json={"error": "model 'inkling-mini-gufo' not found"})

    test_client = TestClient(create_app(parse(CONFIG, "router.toml"), transport=httpx.MockTransport(backends)))
    with pytest.raises(ollama.ResponseError) as raised:
        ollama_client(test_client).chat(model="inkling-mini-gufo", messages=[{"role": "user", "content": "Hi"}])
    assert raised.value.status_code == 404
    assert "nor in the router's file router.toml (its models: qwen4-gufo, cloud, other-gemma)" in str(raised.value)


def test_vaf_router_passes_pull():
    from pathlib import Path

    from visual_agent_forge import cli_router
    assert cli_router.router_command(Path("r.toml"), pull="qwen4-gufo")[-3:] == ["r.toml", "--pull", "qwen4-gufo"]
