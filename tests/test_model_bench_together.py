"""`vaf bench --together`: after each model alone, the models run again at
once, each in its own session and agent file; the report compares writing,
reading and total alone and together and says how long each ran beside the
others. Models that cannot run together are refused before the bench."""

import asyncio

import pytest

from test_model_bench import Script, ollama_server, run_cli  # noqa: F401  (fixture)
from visual_agent_forge import cli
from visual_agent_forge.backend.services import model_bench, model_bench_together, router_status
from visual_agent_forge.backend.services.model_bench import ModelResult, PromptResult
from visual_agent_forge.schemas.dashboard import RouterLocal, RouterStatus


def test_together_runs_the_models_at_once_and_compares(monkeypatch, ollama_server, capsys):  # noqa: F811
    async def no_router():
        return None

    monkeypatch.setattr(router_status, "fetch", no_router)
    script = Script()
    code = run_cli(monkeypatch, script, ["gemma4-26b-flm", "gemma4:26b", "--together", "--no-save"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_OK, out
    # Four sessions of two prompts: each model alone, then both at once
    assert [c["model"] for c in script.calls].count("gemma4-26b-flm") == 8
    table = out.split("## Together")[1]
    assert sum(1 for line in table.splitlines() if line.startswith("| gemma4-26b-flm | vaf_default |")) == 2
    rows = [line for line in table.splitlines() if line.startswith("| gemma4:26b | 60.0 |")]
    assert len(rows) == 1 and "| +0% |" in rows[0] and " of " in rows[0]
    calls = table.split("Model calls per prompt, together:")[1]
    assert "- gemma4:26b (vaf_default), prompt 1: 1,000 · 1.0 s (1,000 T/s, all read) · 40;" in calls
    # Unloaded before the run together, then loaded one by one with the
    # agent's context (no model reads while another one loads), unloaded after
    tail = [(path, body["model"]) for path, body in ollama_server if path in ("/api/generate", "/api/chat")][-6:]
    assert tail == [("/api/generate", "gemma4-26b-flm"), ("/api/generate", "gemma4:26b"),
                    ("/api/chat", "gemma4-26b-flm"), ("/api/chat", "gemma4:26b"),
                    ("/api/generate", "gemma4-26b-flm"), ("/api/generate", "gemma4:26b")]
    loads = [body for path, body in ollama_server if path == "/api/chat"]
    assert loads[0]["options"] == {"num_ctx": 32768, "num_gpu": 99, "num_predict": 1}
    assert "loaded one after the other" in table


@pytest.mark.parametrize("argv, message", [
    (["gemma4:26b", "--together"], "at least two models"),
    (["gemma4:26b", "gemma4:26b", "--together"], "a model twice"),
    (["a", "b", "--together", "--agent", "vaf_slim,vaf_default"], "one agent"),
    (["qwen4-gufo", "nemochonk-gufo", "--together"], "local Gufo"),
])
def test_models_that_cannot_run_together_are_refused(monkeypatch, ollama_server, capsys, argv, message):  # noqa: F811
    async def router():
        return RouterStatus(listen="http://127.0.0.1:11435", file="router.toml", ollama="http://localhost:11434",
                            gufo=RouterLocal(url="http://127.0.0.1:8090", models=["qwen4-gufo", "nemochonk-gufo"]))

    monkeypatch.setattr(router_status, "fetch", router)
    code = run_cli(monkeypatch, Script(), [*argv, "--no-save"])
    assert code != cli.EXIT_OK and message in capsys.readouterr().err


def test_a_gufo_model_beside_another_server_may_run(monkeypatch):
    async def router():
        return RouterStatus(listen="x", file="f", ollama="o",
                            gufo=RouterLocal(url="u", models=["qwen4-gufo", "nemochonk-gufo"]))

    monkeypatch.setattr(router_status, "fetch", router)
    asyncio.run(model_bench_together.check(["qwen4-gufo", "gemma4-26b-flm"], ["vaf_default"]))


def test_the_share_beside_the_others_counts_overlaps_once():
    def run(span):
        return ModelResult(model="m", span=span)

    short, long, late = run((0.0, 10.0)), run((0.0, 40.0)), run((5.0, 20.0))
    assert model_bench_together.beside_others(long, [short]) == 0.25
    # Two others overlapping each other: 0-20 of 40 s, not 25
    assert model_bench_together.beside_others(long, [short, late]) == 0.5
    assert model_bench_together.beside_others(short, [long]) == 1.0


def test_writing_and_reading_rates():
    result = ModelResult(model="m", prompts=[
        PromptResult(prompt=1, generation=10.0, generated_tokens=150, rounds=[(6000, 5.0, 40)]),
        PromptResult(prompt=2, generation=10.0, generated_tokens=170)])
    assert model_bench_together.writing_rate(result) == 16.0
    assert model_bench_together.reading_rate(result) == 1200.0
    assert model_bench_together.writing_rate(ModelResult(model="m")) is None


def test_the_json_has_the_together_runs():
    bench = model_bench.Bench(started="now", ollama_version="1", system="s", note="",
                              together=[ModelResult(model="m", span=(0.0, 1.0))])
    assert bench.to_json()["together"][0]["span"] == (0.0, 1.0)


def test_the_local_gufo_is_loaded_first(monkeypatch, ollama_server, capsys):  # noqa: F811
    async def router():
        return RouterStatus(listen="x", file="f", ollama="o", gufo=RouterLocal(url="u", models=["qwen4-gufo"]))

    monkeypatch.setattr(router_status, "fetch", router)
    code = run_cli(monkeypatch, Script(), ["gemma4:12b", "qwen4-gufo", "--together", "--no-save"])
    assert code == cli.EXIT_OK, capsys.readouterr().out
    # Its start unloads Ollama's chat models: first the Gufo, then the others
    assert [body["model"] for path, body in ollama_server if path == "/api/chat"] == ["qwen4-gufo", "gemma4:12b"]
