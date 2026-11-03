"""Setup check: Ollama reachable? models installed? pull with progress (fake Ollama)."""

import asyncio
import json

import httpx
import pytest

from visual_agent_forge import cli, setup_check
from visual_agent_forge.config import settings

_REAL_CLIENT, _REAL_ASYNC_CLIENT = httpx.Client, httpx.AsyncClient


class FakeOllama:
    def __init__(self, installed, fail_pull=None, version=None):
        self.installed = list(installed)
        self.fail_pull = fail_pull
        self.pulled = []
        self.version = version  # None: the server has no /api/version

    def handler(self, request):
        if request.url.path == "/api/version" and self.version:
            return httpx.Response(200, json={"version": self.version})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"model": m} for m in self.installed]})
        if request.url.path == "/api/show":
            name = json.loads(request.content)["model"]
            if name not in self.installed:
                return httpx.Response(404, json={"error": f"model '{name}' not found"})
            capabilities = ["embedding"] if "embed" in name else ["completion", "tools"]
            return httpx.Response(200, json={"capabilities": capabilities})
        if request.url.path == "/api/pull":
            name = json.loads(request.content)["model"]
            if name == self.fail_pull:
                lines = [{"status": "pulling manifest"}, {"error": f"pull model manifest: file does not exist"}]
            else:
                self.pulled.append(name)
                self.installed.append(name)
                lines = [
                    {"status": "pulling manifest"},
                    {"status": "pulling abc", "digest": "sha256:abc", "total": 2000, "completed": 1000},
                    {"status": "pulling abc", "digest": "sha256:abc", "total": 2000, "completed": 2000},
                    {"status": "success"},
                ]
            return httpx.Response(200, content="\n".join(json.dumps(line) for line in lines) + "\n")
        return httpx.Response(404)


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "qwen3.5:9b")
    monkeypatch.setattr(settings, "DEFAULT_EMBEDDINGS_MODEL", "qwen3-embedding:4b")
    monkeypatch.setattr(settings, "DEFAULT_VISION_MODEL", "gemma3:12b")
    monkeypatch.setenv("VAF_DEFAULT_MODEL", "qwen3.5:9b")  # chosen before: the first start does not ask
    fake = FakeOllama(installed=["qwen3-embedding:4b", "llama3:latest"])
    transport = httpx.MockTransport(fake.handler)
    monkeypatch.setattr(setup_check.httpx, "Client", lambda *a, **k: _REAL_CLIENT(transport=transport, **k))
    monkeypatch.setattr(setup_check.httpx, "AsyncClient",
                        lambda *a, **k: _REAL_ASYNC_CLIENT(transport=transport, **k))
    return fake


def test_status_lists_missing_models(ollama):
    status = setup_check.check()
    assert status.reachable and not status.ok
    assert [m.name for m in status.missing] == ["qwen3.5:9b", "gemma3:12b"]
    assert [m.name for m in status.missing_required] == ["qwen3.5:9b"]


def test_tag_matching_and_cloud_models(ollama, monkeypatch):
    assert setup_check.is_installed("llama3", ["llama3:latest"])
    assert not setup_check.is_installed("llama3:70b", ["llama3:latest"])
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "gpt-oss:120b-cloud")
    status = setup_check.check()
    assert "gpt-oss:120b-cloud" not in [m.name for m in status.missing]  # nothing to pull


def test_unreachable_ollama(monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("Connection refused")

    transport = httpx.MockTransport(refuse)
    monkeypatch.setattr(setup_check.httpx, "Client", lambda *a, **k: _REAL_CLIENT(transport=transport, **k))
    status = setup_check.check()
    assert not status.reachable and not status.ok and "does not answer" in status.error


def test_pull_reports_progress_and_errors(ollama):
    steps = list(setup_check.pull("qwen3.5:9b"))
    assert [s.status for s in steps] == ["pulling manifest", "pulling abc", "pulling abc", "success"]
    assert steps[1].fraction == 0.5 and steps[2].fraction == 1.0
    ollama.fail_pull = "nope:1b"
    with pytest.raises(RuntimeError, match="file does not exist"):
        list(setup_check.pull("nope:1b"))


def test_async_check_and_pull(ollama):
    async def scenario():
        status = await setup_check.check_async()
        steps = [p async for p in setup_check.pull_async(status.missing_required[0].name)]
        return status, steps, await setup_check.check_async()

    before, steps, after = asyncio.run(scenario())
    assert before.missing_required and steps[-1].status == "success" and after.ok


def test_first_start_asks_in_a_terminal(ollama):
    answers = iter(["", "n"])  # required model: default yes; vision: declined
    lines = []
    status = setup_check.first_start(interactive=True, ask=lambda q: next(answers), out=lines.append)
    assert ollama.pulled == ["qwen3.5:9b"] and status.ok
    assert any(" 50% of 2.0 KB" in line for line in lines)


def test_first_start_without_terminal_only_hints(ollama):
    lines = []
    setup_check.first_start(interactive=False, ask=lambda q: pytest.fail("must not ask"), out=lines.append)
    assert ollama.pulled == [] and any("vaf setup" in line for line in lines)


def test_first_start_is_silent_when_the_required_models_are_there(ollama):
    ollama.installed += ["qwen3.5:9b"]  # the optional vision model is still missing
    lines = []
    setup_check.first_start(interactive=True, ask=lambda q: pytest.fail("must not ask"), out=lines.append)
    assert lines == []


def test_vaf_setup(ollama, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["setup"]) == cli.EXIT_FAILED  # unattended without --yes: report only
    assert ollama.pulled == []
    assert cli.main(["setup", "--yes"]) == cli.EXIT_OK
    assert ollama.pulled == ["qwen3.5:9b"]  # the optional vision model only on request
    assert cli.main(["setup", "--yes", "--with-vision"]) == cli.EXIT_OK
    assert ollama.pulled == ["qwen3.5:9b", "gemma3:12b"]
    assert cli.main(["setup"]) == cli.EXIT_OK
    assert "All required models are installed" in capsys.readouterr().out


def test_one_model_for_chat_and_vision_is_listed_once(monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "gemma4:12b")
    monkeypatch.setattr(settings, "DEFAULT_VISION_MODEL", "gemma4:12b")
    monkeypatch.setattr(settings, "DEFAULT_EMBEDDINGS_MODEL", "qwen3-embedding:4b")
    monkeypatch.setattr(settings, "BUILDER_MODEL_SETTING", "")
    models = setup_check.required_models()
    assert [(m.role, m.name, m.required) for m in models] == [
        ("chat + builder + vision", "gemma4:12b", True), ("embeddings", "qwen3-embedding:4b", True)]
    # A builder of its own is required too: Build a flow needs it
    monkeypatch.setattr(settings, "BUILDER_MODEL_SETTING", "qwen3.8:27b")
    models = setup_check.required_models()
    assert [(m.role, m.name, m.required) for m in models] == [
        ("chat + vision", "gemma4:12b", True), ("embeddings", "qwen3-embedding:4b", True),
        ("builder", "qwen3.8:27b", True)]



# --- choosing the models on the first start -------------------------------------------------


@pytest.fixture
def first_time(ollama, monkeypatch, tmp_path):
    # save_app_settings writes os.environ: a copy, so nothing leaks into other tests
    monkeypatch.setattr(setup_check.os, "environ", dict(setup_check.os.environ))
    for key, _ in setup_check.MODEL_SETTINGS.values():
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("ALLOW_CLOUD_MODELS", raising=False)
    monkeypatch.setattr(settings, "DIR", tmp_path)
    (tmp_path / ".env").write_text("# my settings\nOLLAMA_HOST=http://gpu-box:11434\n# VAF_DEFAULT_MODEL=old\n")
    return ollama


def run_first_start(answers):
    questions, lines = [], []
    answers = iter(answers)

    def ask(question):
        questions.append(question)
        return next(answers)

    status = setup_check.first_start(interactive=True, ask=ask, out=lines.append)
    return status, questions, lines


def test_the_first_start_asks_for_the_models_and_saves_them(first_time, tmp_path):
    # Installed (sorted): 1) llama3:latest 2) qwen3-embedding:4b
    # chat, vision, embeddings; then: pull the embeddings model? yes; the optional vision model? no
    status, questions, lines = run_first_start(["4", "1", "", "", "qwen3-embedding:0.6b", "y", "n"])
    assert "Chat model: agents with model: default [qwen3.5:9b]: " in questions
    assert any("1) llama3:latest" in line for line in lines)
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=llama3:latest" in env and "# VAF_DEFAULT_MODEL=old" not in env
    assert "VAF_DEFAULT_VISION_MODEL=gemma3:12b" in env  # Enter: the suggestion (its own model here)
    assert "VAF_DEFAULT_EMBEDDINGS_MODEL=qwen3-embedding:0.6b" in env
    assert "OLLAMA_HOST=http://gpu-box:11434" in env and "# my settings" in env  # other lines stay
    assert settings.DEFAULT_MODEL == "llama3:latest"  # used right away
    assert first_time.pulled == ["qwen3-embedding:0.6b"]  # the new embeddings model, pulled after asking
    assert setup_check.models_chosen()


def test_a_cloud_model_asks_whether_cloud_models_are_allowed(first_time, tmp_path):
    status, questions, _ = run_first_start(["4", "gemma4:31b-cloud", "", "", "", "y", "n"])
    assert "Allow cloud models for all projects?" in questions[5]
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=gemma4:31b-cloud" in env and "ALLOW_CLOUD_MODELS=true" in env
    assert "VAF_DEFAULT_VISION_MODEL=gemma3:12b" in env
    assert first_time.pulled == []  # cloud models are not pulled


def test_asked_once_and_never_without_a_terminal(first_time):
    setup_check.first_start(interactive=False, ask=lambda q: pytest.fail("must not ask"), out=lambda line: None)
    run_first_start(["", "n", "n", "n"])
    def no_model_questions(question):
        assert "model:" not in question.split("?")[0].lower() or question.startswith("Pull "), "asked again"
        return "n"  # pull questions for missing models still come

    setup_check.first_start(interactive=True, ask=no_model_questions, out=lambda line: None)



def test_a_model_that_cannot_do_the_job_is_asked_about(first_time, tmp_path):
    # 2) qwen3-embedding:4b as chat model: refused once, then 1) llama3
    status, questions, lines = run_first_start(["4", "2", "", "1", "", "", "", "n"])
    assert any("2) qwen3-embedding:4b  (embeddings)" in line for line in lines)
    assert any("1) llama3:latest  (chat, tools)" in line for line in lines)
    assert any("qwen3-embedding:4b cannot chat (probably an embeddings model). Use it anyway?" in q for q in questions)
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=llama3:latest" in env
    assert "VAF_DEFAULT_EMBEDDINGS_MODEL=qwen3-embedding:4b" in env



def test_a_vision_model_like_the_chat_model_is_not_saved(first_time, tmp_path, monkeypatch):
    # The vision model follows the chat model unless it is set on its own
    monkeypatch.setattr(settings, "VISION_MODEL_SETTING", "")
    (tmp_path / ".env").write_text("VAF_DEFAULT_VISION_MODEL=old-vision\n")
    # vision: Enter = the chat model; the fake llama3 sees no images: use it anyway
    run_first_start(["4", "llama3:latest", "", "", "y", "", "n", "n"])
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=llama3:latest" in env and "VAF_DEFAULT_VISION_MODEL" not in env
    assert settings.DEFAULT_VISION_MODEL == "llama3:latest"
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "gemma4:26b")
    assert settings.DEFAULT_VISION_MODEL == "gemma4:26b"  # follows a later change too


def test_a_size_sets_the_measured_models(first_time, tmp_path):
    """Large: gemma4:26b for the agents, qwen3.8:27b for the builder (the
    one that built right flows); nothing hidden, the settings in .env."""
    status, questions, lines = run_first_start(["9", "3", "n", "n", "n", "n"])
    assert questions[:2] == ["Choice [2]: ", "Choice [2]: "]  # 9 is no choice: asked again
    assert any("3  Large    32 GB or more: agents gemma4:26b, builder qwen3.8:27b" in line for line in lines)
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=gemma4:26b" in env and "VAF_BUILDER_MODEL=qwen3.8:27b" in env
    assert "VAF_DEFAULT_VISION_MODEL" not in env  # follows the chat model
    assert settings.BUILDER_MODEL == "qwen3.8:27b"
    assert any(q.startswith("Pull qwen3.8:27b (builder) now?") for q in questions)


def test_enter_takes_standard_and_the_builder_follows_the_chat_model(first_time, tmp_path):
    run_first_start(["", "n", "n"])
    env = (tmp_path / ".env").read_text()
    assert "VAF_DEFAULT_MODEL=gemma4:12b" in env and "VAF_BUILDER_MODEL" not in env
    assert settings.BUILDER_MODEL == "gemma4:12b"


def test_an_agent_with_model_default_builder_gets_the_builder_model(monkeypatch):
    from visual_agent_forge.schemas.models import resolve_model

    assert resolve_model("default-builder", "gemma4:26b", "gemma4:26b", "qwen3.8:27b") == "qwen3.8:27b"
    assert resolve_model("default", "gemma4:26b", "gemma4:26b", "qwen3.8:27b") == "gemma4:26b"


def test_vaf_setup_reports_what_decision_steps_need(ollama, monkeypatch, capsys):
    """Decision steps: their model is optional and listed apart (the first
    start and the UI never ask for it); a server older than v0.35 is
    reported; --with-decisions pulls the model."""
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr(settings, "DECISION_MODEL", "nimble")
    ollama.installed += ["qwen3.5:9b"]
    ollama.version = "0.12.6"
    status = setup_check.check()
    assert status.server_version == "0.12.6" and status.decisions.server_ok is False
    assert "nimble" not in [m.name for m in status.models]  # not one of the models the first start asks for

    assert cli.main(["setup"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "(v0.12.6)" in out and "· nimble" in out and "decision steps in flows (optional" in out
    assert "Ollama v0.12.6 is too old for decision steps: they need v0.35.0 or later." in out

    ollama.version = "0.35.1"
    assert cli.main(["setup", "--yes", "--with-decisions"]) == cli.EXIT_OK
    assert ollama.pulled == ["nimble"]
    assert cli.main(["setup"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "✔ nimble" in out and "too old" not in out and setup_check.check().decisions.ready


def test_versions():
    assert setup_check.parse_version("0.35.0-rc1") == (0, 35, 0)
    assert setup_check.parse_version("v1.2") == (1, 2, 0)
    assert setup_check.parse_version("unknown") is None
    support = setup_check.DecisionSupport("nimble", True, None)
    assert support.server_ok is None and support.ready  # unknown version: try it
