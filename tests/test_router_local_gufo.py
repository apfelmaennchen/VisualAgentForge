"""The router's local Gufo (src/vaf_router/local_gufo.py): started on
demand, one at a time, Ollama's chat models unloaded before, stopped when
idle or asked to. podman is a fake that records its commands; the HTTP
side is httpx.MockTransport, the client the ollama library VAF uses."""

import asyncio
import json
import sys
import time

import httpx
import ollama
import pytest
from fastapi.testclient import TestClient

from vaf_router import __main__ as router_main
from vaf_router.config import ConfigError, parse
from vaf_router.local_gufo import CONTAINER, LocalGufo, LocalGufoError, pull, run_args, run_command
from vaf_router.server import create_app

CONFIG = """
ollama = "http://localhost:11434"

[gufo]
port = 8090
idle_stop = 900

[models.qwen4-gufo]
kind = "gufo"
gufo_model = "qwen4-35b-a3b-q4"
context = 131072
family = "qwen35"
capabilities = ["completion", "tools", "thinking"]

[models.qwen27-gufo]
kind = "gufo"
gufo_model = "qwen27-q4"
context = 98304
gufo_options = ["--sessions", "2"]
"""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    # The router creates Gufo's models folder under the home: a test's own
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))


def sse(*events) -> bytes:
    return ("".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n").encode()


class Machine:
    """podman and the servers: which model the container holds, what reached Ollama."""

    def __init__(self, starts=True):
        self.commands: list[list[str]] = []
        self.running: str | None = None
        self.starts = starts
        self.unloaded: list[str] = []

    async def podman(self, args):
        self.commands.append(args)
        if args[:2] == ["podman", "run"]:
            self.running = args[args.index("--model") + 1] if self.starts else None
            return 0, "abc123"
        if args[:2] == ["podman", "rm"]:
            self.running = None
            return 0, ""
        if args[:2] == ["podman", "inspect"]:
            return 0, "true" if self.running else "false"
        if args[:2] == ["podman", "logs"]:
            return 0, "error: model qwen4-35b-a3b-q4 needs 30 GB, 12 GB free"
        return 0, ""

    def runs(self):
        return [c[c.index("--model") + 1] for c in self.commands if c[:2] == ["podman", "run"]]

    def http(self, request: httpx.Request) -> httpx.Response:
        host, port, path = request.url.host, request.url.port, request.url.path
        if port == 8090 and path == "/ready":
            return httpx.Response(200 if self.running else 503, json={"status": "loading"})
        if port == 8090 and path == "/v1/chat/completions":
            events = [{"choices": [{"index": 0, "delta": {"content": f"hi from {self.running}"},
                                    "finish_reason": None}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 10, "completion_tokens": 3}}]
            return httpx.Response(200, content=sse(*events), headers={"content-type": "text/event-stream"})
        if host == "localhost" and path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "gemma4:26b"}, {"name": "qwen3-embedding:4b"}]})
        if host == "localhost" and path == "/api/show":
            name = json.loads(request.content)["model"]
            return httpx.Response(200, json={"capabilities": ["embedding"] if "embedding" in name else
                                             ["completion", "tools"]})
        if host == "localhost" and path == "/api/generate":
            self.unloaded.append(json.loads(request.content)["model"])
            return httpx.Response(200, json={"done": True})
        return httpx.Response(404)


def router(machine, config=CONFIG):
    parsed = parse(config)
    client = httpx.AsyncClient(transport=httpx.MockTransport(machine.http))
    gufo = LocalGufo(parsed.gufo, parsed.ollama, client, runner=machine.podman, poll=0)
    return TestClient(create_app(parsed, transport=httpx.MockTransport(machine.http), gufo=gufo)), gufo


def chat(test_client, model, num_ctx=None):
    client = ollama.Client(host="http://testserver", transport=test_client._transport)
    options = {"num_ctx": num_ctx} if num_ctx else None
    chunks = list(client.chat(model=model, messages=[{"role": "user", "content": "Hi"}], stream=True,
                              options=options))
    return "".join(c.message.content or "" for c in chunks), chunks[-1]


def test_a_local_gufo_needs_its_model_and_context_and_no_url():
    config = parse(CONFIG)
    route = config.routes["qwen4-gufo"]
    assert route.local and route.url == "http://127.0.0.1:8090" and route.context == 131072
    assert parse('[models.a]\nkind = "gufo"\ngufo_model = "x"\n').routes["a"].context == 0  # no limit
    assert [r.name for r in config.local_routes] == ["qwen4-gufo", "qwen27-gufo"]
    for bad, says in [
        ('[models.a]\nkind = "gufo"\nurl = "http://h:1"\ngufo_model = "x"\ncontext = 1\n', "without url"),
        ('[models.a]\nkind = "openai"\ngufo_model = "x"\ncontext = 1\n', "kind gufo"),
        ('[models.a]\nkind = "gufo"\ngufo_model = "x"\ncontext = 1\ngufo_options = ["--context", "9"]\n',
         "the router sets them"),
        ('[models.a]\nkind = "gufo"\n', "gufo_model"),
        ('[gufo]\nports = 1\n', "unknown keys"),
        ('[models.qwen3.8-gufo]\nkind = "gufo"\n', 'needs quotes, \\[models."qwen3.8-gufo"\\]'),
    ]:
        with pytest.raises(ConfigError, match=says):
            parse(bad)


def test_podman_gets_the_devices_the_context_and_the_models_options():
    config = parse(CONFIG)
    args = run_args(config.gufo, config.routes["qwen27-gufo"], 98304)
    assert args[:6] == ["podman", "run", "-d", "--replace", "--name", CONTAINER]
    assert "/dev/accel/accel0" in args and "127.0.0.1:8090:8090" in args
    assert args[-7:] == ["--context", "98304", "--model", "qwen27-q4", "--no-download", "--sessions", "2"]
    pulling = run_args(config.gufo, config.routes["qwen27-gufo"], 32768, pull=True)
    assert "-d" not in pulling and "-p" not in pulling and "--no-download" not in pulling
    assert pulling[pulling.index("--name") + 1] == "vaf-router-gufo-pull"


def test_the_first_request_starts_it_after_unloading_ollamas_chat_models():
    machine = Machine()
    test_client, gufo = router(machine)
    text, last = chat(test_client, "qwen4-gufo")
    assert text == "hi from qwen4-35b-a3b-q4"
    assert machine.runs() == ["qwen4-35b-a3b-q4"]
    assert machine.unloaded == ["gemma4:26b"]  # the embedding model stays
    assert last.load_duration > 0 and last.total_duration >= last.load_duration
    # Loaded now: no second start, no load time, the lease given back
    _, again = chat(test_client, "qwen4-gufo")
    assert machine.runs() == ["qwen4-35b-a3b-q4"] and again.load_duration == 0
    assert gufo._active == 0


def test_another_local_model_replaces_the_loaded_one_and_ps_shows_it():
    machine = Machine()
    test_client, _ = router(machine)
    chat(test_client, "qwen4-gufo")
    text, _ = chat(test_client, "qwen27-gufo")
    assert text == "hi from qwen27-q4" and machine.runs() == ["qwen4-35b-a3b-q4", "qwen27-q4"]
    loaded = test_client.get("/api/ps").json()["models"]
    assert [m["name"] for m in loaded] == ["gemma4:26b", "qwen3-embedding:4b", "qwen27-gufo"]
    assert loaded[-1]["context_length"] == 32768  # no num_ctx asked: the default


def test_ollamas_load_and_unload_start_and_stop_it():
    machine = Machine()
    test_client, gufo = router(machine)
    loaded = test_client.post("/api/generate", json={"model": "qwen4-gufo"}).json()
    assert loaded["done_reason"] == "load" and machine.running == "qwen4-35b-a3b-q4"
    gone = test_client.post("/api/generate", json={"model": "qwen4-gufo", "keep_alive": 0}).json()
    assert gone["done_reason"] == "unload" and machine.running is None and gufo.loaded is None
    refused = test_client.post("/api/generate", json={"model": "qwen4-gufo", "prompt": "Hi"})
    assert refused.status_code == 400


def test_a_failed_start_says_gufos_words_and_removes_the_container():
    machine = Machine(starts=False)
    test_client, gufo = router(machine)
    answer = test_client.post("/api/chat", json={"model": "qwen4-gufo", "messages": [], "stream": False})
    assert answer.status_code == 503
    assert "qwen4-gufo (local Gufo, qwen4-35b-a3b-q4)" in answer.json()["error"]
    assert "needs 30 GB" in answer.json()["error"]
    assert machine.commands[-1][:3] == ["podman", "rm", "-f"] and gufo.loaded is None


def test_it_is_stopped_when_idle_and_with_the_router():
    machine = Machine()
    test_client, gufo = router(machine)
    with test_client:
        chat(test_client, "qwen4-gufo")
        assert not asyncio.run(gufo.stop_if_idle())
        gufo.last_used = time.monotonic() - 901
        assert asyncio.run(gufo.stop_if_idle()) and machine.running is None
        chat(test_client, "qwen4-gufo")
    assert machine.running is None  # the router's end stopped it


def test_a_switch_waits_for_the_running_request():
    machine = Machine()
    config = parse(CONFIG)

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(machine.http))
        gufo = LocalGufo(config.gufo, config.ollama, client, runner=machine.podman, poll=0)
        first = await gufo.acquire(config.routes["qwen4-gufo"])
        other = asyncio.create_task(gufo.acquire(config.routes["qwen27-gufo"]))
        await asyncio.sleep(0.05)
        assert not other.done() and machine.running == "qwen4-35b-a3b-q4"
        await first.release()
        await first.release()  # once only
        second = await asyncio.wait_for(other, 5)
        assert machine.running == "qwen27-q4" and gufo._active == 1
        await second.release()
        await client.aclose()

    asyncio.run(scenario())


def test_ollama_on_another_machine_is_not_unloaded():
    machine = Machine()
    test_client, _ = router(machine, CONFIG.replace("http://localhost:11434", "http://ollama-box:11434"))
    chat(test_client, "qwen4-gufo")
    assert machine.unloaded == []


def test_check_shows_a_local_model_as_started_on_demand():
    lines: list[str] = []

    def podman(args):
        return (0, "") if args[0] == "image" else (0, "qwen27-gufo")

    assert router_main.check_local(parse(CONFIG), lines.append, podman=podman)
    assert "qwen4-35b-a3b-q4, context from num_ctx (up to 131072), started on demand; image there" in lines[0]
    assert "running now" in lines[1]


def test_a_command_that_leaves_a_child_behind_does_not_hang_the_router():
    # As podman run -d: prints the container's id, conmon keeps running
    # with the output; reading a pipe to its end waited forever
    leaves_child = [sys.executable, "-c",
                    "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(5)']);"
                    " print('abc123')"]
    code, output = asyncio.run(asyncio.wait_for(run_command(leaves_child), 3))
    assert code == 0 and output.strip() == "abc123"
    assert asyncio.run(run_command(["no-such-podman-here"]))[0] == 127


def contexts(machine):
    return [int(c[c.index("--context") + 1]) for c in machine.commands if c[:2] == ["podman", "run"]]


def test_the_context_comes_from_num_ctx_and_only_a_larger_one_restarts():
    machine = Machine()
    test_client, gufo = router(machine)
    chat(test_client, "qwen4-gufo", num_ctx=98304)        # a builder
    chat(test_client, "qwen4-gufo", num_ctx=65536)        # smaller: runs as it is
    assert contexts(machine) == [98304]
    _, last = chat(test_client, "qwen4-gufo", num_ctx=131072)  # Trico: restarted with more
    assert contexts(machine) == [98304, 131072] and last.load_duration > 0
    chat(test_client, "qwen4-gufo", num_ctx=98304)        # the builder again: no reload back
    assert contexts(machine) == [98304, 131072] and gufo.context == 131072
    # A request without num_ctx: the default, or the file's limit if smaller
    chat(test_client, "qwen27-gufo")
    assert contexts(machine)[-1] == 32768


def test_a_num_ctx_above_the_files_limit_is_refused_before_any_start():
    machine = Machine()
    test_client, _ = router(machine)
    answer = test_client.post("/api/chat", json={"model": "qwen4-gufo", "messages": [], "stream": False,
                                                 "options": {"num_ctx": 262144}})
    assert answer.status_code == 400 and "limit in the router's file (context = 131072)" in answer.json()["error"]
    assert machine.runs() == []
    show = test_client.post("/api/show", json={"model": "qwen4-gufo"}).json()
    assert show["model_info"]["qwen35.context_length"] == 131072


def test_loading_through_ollamas_api_takes_num_ctx():
    machine = Machine()
    test_client, gufo = router(machine)
    test_client.post("/api/generate", json={"model": "qwen4-gufo", "options": {"num_ctx": 65536}})
    assert contexts(machine) == [65536] and gufo.context == 65536


def test_a_model_not_downloaded_is_refused_at_once_with_how_to_pull_it():
    machine = Machine(starts=False)

    async def not_installed(args):
        if args[:2] == ["podman", "logs"]:
            machine.commands.append(args)
            return 0, "Model qwen27-q4 is not installed; --no-download given"
        return await machine.podman(args)

    test_client, gufo = router(machine)
    gufo.runner = not_installed
    answer = test_client.post("/api/chat", json={"model": "qwen27-gufo", "messages": [], "stream": False})
    assert answer.status_code == 503
    assert "qwen27-q4 is not downloaded yet; download it with 'vaf router --pull qwen27-gufo'" in answer.json()["error"]


class Pulling:
    """podman run in the foreground: Gufo's lines, then it would load."""

    def __init__(self, lines):
        import io
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.waited = False

    def wait(self):
        self.waited = True


def test_pull_shows_gufos_progress_and_stops_before_loading():
    config = parse(CONFIG)
    shown, stopped = [], []
    started = {}

    def popen(args, **_):
        started["args"] = args
        return Pulling(["Downloading 19.73 GB over 16 connections", "19.73 GB / 19.73 GB  109 MB/s",
                        "Installed qwen27-q4", "[INFO] [loader] event=load_started kind=text",
                        "[INFO] [server] event=listening"])

    assert pull(config.gufo, config.routes["qwen27-gufo"], shown.append, popen=popen, stop=stopped.append)
    assert "Installed qwen27-q4" in shown and "event=listening" not in "\n".join(shown)
    assert shown[-1] == "✔ qwen27-gufo: qwen27-q4 downloaded"
    assert stopped == [["podman", "rm", "-f", "-t", "5", "vaf-router-gufo-pull"]]
    # Gufo ended without loading (e.g. the name unknown to it): not downloaded
    failed = pull(config.gufo, config.routes["qwen27-gufo"], shown.append,
                  popen=lambda *a, **k: Pulling(["error: unknown model"]), stop=stopped.append)
    assert not failed and shown[-1].startswith("✘")


def test_pull_is_only_for_a_local_gufo(capsys):
    config = parse(CONFIG + '\n[models.remote]\nurl = "http://gpu-box:8081"\nkind = "gufo"\n', "router.toml")
    lines = []
    assert router_main.pull_model(config, "remote", lines.append) == 2
    assert "only for a local Gufo" in lines[0] and "qwen4-gufo, qwen27-gufo" in lines[0]
    assert router_main.pull_model(config, "nothing", lines.append) == 2


def test_a_d_bus_refusal_says_to_restart_the_terminal_session():
    async def runner(args):
        if args[:2] == ["podman", "run"]:
            return 126, "Error: crun: sd-bus call: Operation not permitted: Permission denied: OCI permission denied"
        return 0, ""

    config = parse(CONFIG)
    gufo = LocalGufo(config.gufo, "http://127.0.0.1:1", httpx.AsyncClient(), runner=runner)
    with pytest.raises(LocalGufoError, match="restart your terminal session"):
        asyncio.run(gufo._start(config.routes["qwen4-gufo"], 32768))
