"""`vaf bench`: the template's default agent with the weather stand-in runs
two prompts per model through the job worker and the real ReAct loop; the
report has the telemetry's numbers and checks the tool calls and the
warmest city. Ollama is replaced: its chat streams scripted answers, its
show/ps/generate endpoints a MockTransport."""

import json
import re

import httpx
import ollama
import pytest

from visual_agent_forge import cli
from visual_agent_forge.backend.forge.tools import get_all_tools_map, resolve_tools
from visual_agent_forge.backend.forge.tools.library import bench_weather_tool
from visual_agent_forge.backend.services import model_bench
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.config import settings

NAME = bench_weather_tool.NAME


def warmest_of(places):
    highs = {p: max(bench_weather_tool.daily_highs(p, 1).values()) for p in places}
    return max(highs, key=highs.get)


class Script:
    """Answers like a model: tool calls for the prompt's cities, then text."""

    def __init__(self, cloud=False, wrong_last_line=False, other_tool=None):
        self.cloud = cloud
        self.wrong_last_line = wrong_last_line
        self.other_tool = other_tool
        self.calls = []

    def chunk(self, message, prompt_tokens, eval_tokens):
        done = {"message": message, "done": True, "done_reason": "stop",
                "prompt_eval_count": prompt_tokens, "eval_count": eval_tokens}
        if not self.cloud:
            done.update(load_duration=2e9 if len(self.calls) == 1 else 1e7, prompt_eval_duration=1e9,
                        eval_duration=2e9, total_duration=3.5e9)
        return [done]

    def __call__(self, client, model, messages, tools=None, stream=True, options=None, think=None, **_):
        self.calls.append({"model": model, "tools": [t["function"]["name"] for t in tools or []],
                           "options": options, "system": messages[0]["content"]})
        last = messages[-1]
        if last["role"] == "user":
            cities = ["Hamburg", "München"] if "Hamburg" in last["content"] else ["Berlin", "Cologne"]
            tool_calls = [{"function": {"name": NAME, "arguments": {"place": c, "days": 3}}} for c in cities]
            if self.other_tool:
                tool_calls.append({"function": {"name": self.other_tool, "arguments": {}}})
            return iter(self.chunk({"content": "", "tool_calls": tool_calls}, 1000, 40))
        if any("Berlin" in str(m.get("content")) for m in messages if m["role"] == "user"):
            city = warmest_of(["Hamburg", "München", "Berlin", "Cologne"])
            if self.wrong_last_line:
                city = next(c for c in ("Hamburg", "Berlin", "Cologne") if c != city)
            text = f"| City | High |\n|---|---|\n| Hamburg | ... |\n\nWarmest tomorrow: **{city}**"
        else:
            text = "Hamburg: mild. Munich: sunny."
        return iter(self.chunk({"content": text}, 3000, 200))


@pytest.fixture
def ollama_server(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DIR", tmp_path / "data")
    # vaf bench installs the CLI's decider (nobody approves); restored after each test
    monkeypatch.setattr(approval_registry, "decider", None)
    requests = []

    def handler(request):
        body = json.loads(request.content or b"{}")
        requests.append((request.url.path, body))
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.35.1"})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={
                "details": {"family": "gemma4", "parameter_size": "12.2B", "quantization_level": "Q4_K_M"},
                "model_info": {"gemma4.context_length": 131072}, "capabilities": ["completion", "tools", "vision"]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": "gemma4:12b", "model": "gemma4:12b", "size": 11_200_000_000,
                 "size_vram": 11_200_000_000, "context_length": 64535}]})
        return httpx.Response(200, json={})

    monkeypatch.setattr(model_bench, "ollama_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return requests


def run_cli(monkeypatch, script, argv):
    monkeypatch.setattr(ollama.Client, "chat", lambda client, **kwargs: script(client, **kwargs))
    return cli.main(["bench", *argv])


def test_the_stand_in_is_the_same_everywhere_and_as_large_as_a_real_forecast():
    text = bench_weather_tool.bench_weather_forecast(place="Hamburg", days=3)
    same = bench_weather_tool.bench_weather_forecast(place="hamburg, Germany", days=3)
    assert text.splitlines()[1:] == same.splitlines()[1:]  # the numbers; the heading repeats the name
    assert len(text.splitlines()) == 2 + 3 * 24 and len(text) > 3000  # about 1,500 tokens
    highs = {c: max(bench_weather_tool.daily_highs(c, 1).values()) for c in ("Hamburg", "Munich", "Berlin", "Cologne")}
    assert len(set(highs.values())) == 4  # one warmest city, no tie


def test_the_stand_in_is_not_in_the_library_but_an_agent_gets_it_by_name():
    assert NAME not in get_all_tools_map()
    assert NAME not in {getattr(t, "tool_name", "") for t in resolve_tools(["*"])}
    with_star = resolve_tools(["*", NAME])
    assert len(with_star) == len(resolve_tools(["*"])) + 1 and with_star[-1].tool_name == NAME
    assert [t.tool_name for t in resolve_tools(["calculator", NAME])] == ["calculator", NAME]


def test_bench_runs_the_default_agent_cold_then_warm_and_reports(monkeypatch, ollama_server, capsys):
    script = Script()
    code = run_cli(monkeypatch, script, ["gemma4:12b", "--option", "draft_num_predict=3", "--num-ctx", "16384",
                                         "--note", "Ryzen AI Max 385"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_OK, out
    # The template's default agent: every tool plus the stand-in, its prompt, the options given
    first = script.calls[0]
    # vaf_default's 28 tools plus the stand-in; its weather skill left out (it would go online)
    assert first["tools"][-1] == NAME and "websearch" in first["tools"] and len(first["tools"]) == 30
    assert "open_meteo_weather" not in first["system"] and "delegate_email" in first["system"]
    assert "general-purpose agent of Visual Agent Forge" in first["system"] and "bench_weather_forecast" in first["system"]
    assert first["options"]["num_ctx"] == 16384 and first["options"]["draft_num_predict"] == 3
    assert first["model"] == "gemma4:12b"
    # Unloaded before the first prompt (cold start)
    # Unloaded before the first prompt (cold start)
    unloads = [path for path, body in ollama_server if path == "/api/generate"]
    assert ("/api/generate", {"model": "gemma4:12b", "keep_alive": 0}) == ollama_server[2]
    assert len(unloads) == 2  # and afterwards, so the next model starts with free memory

    rows = [line for line in out.splitlines() if line.startswith("| gemma4:12b |")]
    assert len(rows) == 2
    assert "| 1 | 2.0 s |" in rows[0] and "4,000 @ 2,000 T/s" in rows[0] and "240 @ 60.0 T/s" in rows[0]
    assert "✔ 2/2" in rows[0] and rows[0].endswith("| – |")
    assert "/ 16,384" in rows[0]
    assert "✔ 2/2" in rows[1] and re.search(r"\| ✔ (Hamburg|Munich|Berlin|Cologne) \|$", rows[1])
    assert "Ryzen AI Max 385" in out and "Ollama 0.35.1" in out
    assert "- vaf_default: num_ctx 16384, num_gpu 99, draft_num_predict 3\n" in out
    # auto: gemma4 leaves the thinking of earlier turns out (per model, so in the model's line)
    assert "gemma4:12b: gemma4; 12.2B; Q4_K_M; completion, tools, vision; context up to 131,072; " \
           "loaded 11.2 GB by ollama ps, 100% on the GPU; thinking of earlier turns left out (auto: gemma4 family)" in out

    # Each model call: whether the cache served the prompt shows in its seconds
    assert "- gemma4:12b (vaf_default), prompt 1: 1,000 · 1.0 s (1,000 T/s, all read) · 40; 3,000 (+1,960 new) · 1.0 s (1,960 new T/s) · 200" in out
    assert "probably only part of it" not in out  # 11.2 GB for 12.2B parameters: plausible

    saved = sorted((settings.DIR / settings.BENCH_DIRNAME).iterdir())
    assert [p.suffix for p in saved] == [".json", ".md"]
    data = json.loads(saved[0].read_text(encoding="utf-8"))
    assert data["results"][0]["prompts"][1]["warmest_named"] is True


def test_a_wrong_answer_other_tools_and_a_warm_start_show(monkeypatch, ollama_server, capsys):
    code = run_cli(monkeypatch, Script(wrong_last_line=True, other_tool="get_current_datetime"),
                   ["gemma4:12b", "--warm", "--no-save"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_OK
    rows = [line for line in out.splitlines() if line.startswith("| gemma4:12b |")]
    assert "✔ 2/2 (+get_current_datetime)" in rows[0]
    assert re.search(r"\| ✘ \w+ \|$", rows[1])
    assert not any(path == "/api/generate" for path, _ in ollama_server)
    assert not (settings.DIR / settings.BENCH_DIRNAME).exists()


def test_cloud_models_report_their_wall_time(monkeypatch, ollama_server, capsys):
    assert run_cli(monkeypatch, Script(cloud=True), ["gemma4:31b-cloud", "--json", "--no-save"]) == cli.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    first = data["results"][0]["prompts"][0]
    assert first["cloud"] and first["load"] == 0 and first["prefill_tokens"] == 4000
    assert first["places_called"] == 2
    assert not any(path == "/api/generate" for path, _ in ollama_server)  # nothing to unload


def test_a_failing_model_is_reported_and_the_next_one_still_runs(monkeypatch, ollama_server, capsys):
    script = Script()

    def chat(client, model, **kwargs):
        if model == "missing:1b":
            raise ollama.ResponseError("model 'missing:1b' not found", 404)
        return script(client, model, **kwargs)

    code = run_cli(monkeypatch, chat, ["missing:1b", "gemma4:12b", "--no-save"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_FAILED
    assert re.search(r"\| missing:1b \| vaf_default \| 1 \| ✘ .*not found", out)
    assert len([line for line in out.splitlines() if line.startswith("| gemma4:12b |")]) == 2


def test_each_model_runs_as_each_agent_asked_for(monkeypatch, ollama_server, capsys):
    script = Script()
    code = run_cli(monkeypatch, script, ["gemma4:12b", "--agent", "vaf_slim,vaf_max", "--no-save", "--warm"])
    out = capsys.readouterr().out
    assert code == cli.EXIT_OK, out
    rows = [line for line in out.splitlines() if line.startswith("| gemma4:12b |")]
    assert [row.split(" | ")[1] for row in rows] == ["vaf_slim"] * 2 + ["vaf_max"] * 2
    slim, wide = script.calls[0], script.calls[-1]
    # One context size for all (num_ctx: default): no model reload between them
    assert slim["options"]["num_ctx"] == wide["options"]["num_ctx"] == settings.DEFAULT_CONTEXT
    assert len(slim["tools"]) == 9 and "num_gpu" not in slim["options"]
    assert len(wide["tools"]) == len(resolve_tools(["*"])) + 1
    assert "open_meteo_weather" not in wide["system"]  # not in the bench's copy of the template
    assert "- gemma4:12b as vaf_slim:" in out

    assert run_cli(monkeypatch, script, ["gemma4:12b", "--agent", "nobody"]) == cli.EXIT_NOT_STARTED
    assert "no agent 'nobody'" in capsys.readouterr().err


def test_the_three_default_agents_grow_from_slim_to_max():
    from visual_agent_forge.backend.core import agent_loader

    folder = settings.TEMPLATES_DIR / settings.AGENTS_DIRNAME
    agents = [agent_loader.load_from_file(folder / f"{name}.md") for name in model_bench.AGENTS]
    tools = [resolve_tools(agent.tools) for agent in agents]
    assert [len(t) for t in tools] == [len(a.tools) for a in agents[:2]] + [len(get_all_tools_map())]  # no typos
    assert len(tools[0]) < len(tools[1]) < len(tools[2])
    assert set(tools[0]) <= set(tools[1]) <= set(tools[2])
    assert [a.options.num_ctx for a in agents] == [settings.DEFAULT_CONTEXT] * 3
    skills = settings.TEMPLATES_DIR / settings.SKILLS_DIRNAME
    for agent in agents[:2]:
        assert all((skills / name / "SKILL.md").is_file() for name in agent.skills), agent.name


def test_a_memory_smaller_than_the_weights_is_marked():
    """MTP models: ollama ps reported 0.9-1.8 GB for 12B parameters (the draft head)."""
    small = model_bench.ModelInfo(parameters="11.9B", loaded_bytes=900_000_000)
    whole = model_bench.ModelInfo(parameters="11.9B", loaded_bytes=9_300_000_000)
    assert model_bench._too_small(small) and not model_bench._too_small(whole)
    assert not model_bench._too_small(model_bench.ModelInfo(loaded_bytes=900_000_000))  # size unknown


def test_thinking_history_can_be_switched_on_for_models_that_want_it(monkeypatch, ollama_server, capsys):
    """qwen3 keeps its thinking (include_thinking_history: true): the second
    prompt's history then carries the first turn's thinking."""
    script = Script()
    seen = []
    original = script.__call__

    def chat(client, model, messages, **kwargs):
        seen.append(messages)
        return original(client, model, messages, **kwargs)

    run_cli(monkeypatch, chat, ["qwen3.8:27b", "--thinking-history", "--no-save", "--warm"])
    assert "thinking of earlier turns kept" in capsys.readouterr().out
    second_prompt = next(m for m in seen if any("Berlin" in str(x.get("content")) for x in m if x["role"] == "user"))
    assert any(x.get("tool_calls") and len(x["tool_calls"]) == 2 for x in second_prompt)  # turn 1's round, whole


def test_notes_name_a_model_without_tools_and_one_without_cache():
    """deepseek-r1:32b got 1,225 tokens where the tools alone make more:
    its template drops them. mistral-nemo read 5,682 tokens again for 75
    new ones. gemma4 and qwen took the start from the cache."""
    def result(model, rounds, expected=5_000):
        called = 0 if model.startswith("deepseek") else 2
        return model_bench.ModelResult(model=model, expected_prompt=expected, prompts=[
            model_bench.PromptResult(prompt=1, rounds=rounds, places_called=called)])

    bench = model_bench.Bench(started="t", ollama_version="v", system="s", note="", results=[
        result("deepseek-r1:32b", [(1_225, 5.7, 419)]),
        result("mistral-nemo", [(5_607, 10.6, 48), (5_682, 11.1, 829)]),
        result("gemma4:12b", [(5_850, 11.2, 150), (8_759, 6.3, 41), (11_594, 6.8, 596)]),
        result("qwen3.5:9b", [(6_271, 7.5, 157), (11_974, 7.8, 688)]),
    ])
    # granite4.2:30b: the second prompt's first call came mostly from the
    # cache; the call after it read only its new part at the model's pace
    granite = result("granite4.2:30b", [(6_220, 29.3, 177), (8_412, 12.1, 79), (10_626, 12.9, 1_817)])
    granite.prompts.append(model_bench.PromptResult(
        prompt=2, places_called=2, rounds=[(11_300, 4.3, 931), (13_482, 13.9, 62), (15_665, 14.6, 1_817)]))
    bench.results.append(granite)
    # devstral-small-2: prompt 2 (same session) read the whole history again
    devstral = result("devstral-small-2:24b", [(5_609, 21.9, 42), (11_247, 26.0, 642)])
    devstral.prompts.append(model_bench.PromptResult(
        prompt=2, places_called=2, rounds=[(11_919, 46.9, 33), (13_839, 9.3, 239)]))
    bench.results.append(devstral)
    notes = "\n".join(model_bench.notes_section(bench))
    assert "- devstral-small-2:24b: 1 call(s) read the whole prompt again although it had only grown (e.g. +672 tokens in 46.9 s)" in notes
    assert "- deepseek-r1:32b: its first prompt had 1,225 tokens, where the agent's system prompt and tools" in notes
    assert "- mistral-nemo: 1 call(s) read the whole prompt again although it had only grown (e.g. +75 tokens in 11.1 s)" in notes
    assert "gemma4" not in notes and "qwen" not in notes and "granite" not in notes


def test_each_call_shows_its_new_tokens_and_their_pace():
    """qwen3.8:27b on 2026-11-19: each tool result brought about 5,700 new
    tokens, read at about 210 a second from the cache; the bare seconds
    (26.8 s for 12,600 tokens) were read as "no cache"."""
    qwen = model_bench.ModelResult(model="qwen3.8:27b", prompts=[
        model_bench.PromptResult(prompt=1, rounds=[(6_919, 29.9, 135), (12_600, 26.8, 719)]),
        model_bench.PromptResult(prompt=2, rounds=[(13_039, 29.5, 137), (18_648, 28.8, 554)])])
    bench = model_bench.Bench(started="t", ollama_version="v", system="s", note="", results=[qwen])
    text = "\n".join(model_bench.rounds_section(bench))
    assert "prompt 1: 6,919 · 29.9 s (231 T/s, all read) · 135; 12,600 (+5,546 new) · 26.8 s (207 new T/s) · 719" in text
    # Prompt 2's first call: what is new after earlier thinking left the history is not known
    assert "prompt 2: 13,039 · 29.5 s · 137; 18,648 (+5,472 new) · 28.8 s (190 new T/s) · 554" in text
    assert "close to the cold call's pace, the cache worked" in text
    # A local server without timings (Lemonade, FastFlowLM on the NPU) is no cloud model
    npu = model_bench.ModelResult(model="gemma4-it-12b-FLM", prompts=[model_bench.PromptResult(
        prompt=1, places_called=2, cloud=True, model_wall=120.3, prefill_tokens=18_929, generated_tokens=421,
        rounds=[(6_668, 0.0, 42), (12_261, 0.0, 379)])])
    npu_bench = model_bench.Bench(started="t", ollama_version="v", system="s", note="", results=[npu])
    report = model_bench.markdown(npu_bench)
    assert "no timings, 120.3 s" in report and "☁" not in report
    assert "prompt 1: 6,668 · no timings · 42; 12,261 · no timings · 379" in report
    # A few new tokens show no pace (nemotron: +62 in 0.3 s is a fixed moment, not 225 T/s)
    nemotron = model_bench.ModelResult(model="nemotron", prompts=[model_bench.PromptResult(
        prompt=2, rounds=[(14_095, 7.1, 144), (14_301, 0.3, 146)])])
    few = "\n".join(model_bench.rounds_section(model_bench.Bench(
        started="t", ollama_version="v", system="s", note="", results=[nemotron])))
    assert "14,301 (+62 new) · 0.3 s · 146" in few


def test_the_expected_prompt_comes_from_the_agents_files(tmp_path):
    from visual_agent_forge.backend.core import agent_loader

    project = model_bench.make_project(tmp_path)
    path = model_bench.write_agent(project, model_bench.DEFAULT_AGENT, "m", {})
    expected = model_bench._expected_prompt(project, agent_loader.load_from_file(path))
    assert 1_500 < expected < 5_850  # below what gemma4 got for vaf_default (5,850)


def test_a_model_that_writes_its_tool_call_as_text_is_named():
    """qwen2.5-coder:32b had the tools in its prompt (5,369 tokens) and
    called none: 52 tokens, then it stopped."""
    prompt = model_bench.PromptResult(prompt=1, rounds=[(5_369, 27.4, 52)],
                                      answer='{"name": "get_weather_forecast", "arguments": {"place": "Hamburg"}}')
    result = model_bench.ModelResult(model="qwen2.5-coder:32b", expected_prompt=3_000, prompts=[prompt])
    notes = "\n".join(model_bench.notes_section(model_bench.Bench("t", "v", "s", "", [result])))
    assert "- qwen2.5-coder:32b: no tool call in any prompt, though the tools were in its prompt. It wrote the call as text" in notes
    assert '"name": "get_weather_forecast"' in notes


def test_a_model_too_big_for_the_gpu_gets_advice():
    """llama3.3:70b on 64 GB shared memory: radv/amdgpu: Not enough memory."""
    result = model_bench.ModelResult(model="llama3.3:70b", options={"num_ctx": 32768},
                                     error="llama-server process has terminated: radv/amdgpu: Not enough memory "
                                           "for command submission.")
    notes = "\n".join(model_bench.notes_section(model_bench.Bench("t", "v", "s", "", [result])))
    assert "- llama3.3:70b: did not fit into the memory the GPU may use with num_ctx 32,768" in notes
    assert "--num-ctx 8192" in notes


def test_an_answer_that_runs_long_is_named():
    """mistral-small3.2:24b wrote 5,508 tokens for two cities' weather."""
    looping = model_bench.PromptResult(prompt=1, places_called=2, rounds=[(5_609, 21.3, 42), (6_933, 23.1, 5_508)],
                                       answer="Hamburg: sunny, 18 degrees tomorrow.\n" * 40)
    short = model_bench.PromptResult(prompt=2, places_called=2, rounds=[(9_000, 3.0, 600)], answer="Munich")
    result = model_bench.ModelResult(model="mistral-small3.2:24b", prompts=[looping, short])
    notes = "\n".join(model_bench.notes_section(model_bench.Bench("t", "v", "s", "", [result])))
    assert "- mistral-small3.2:24b, prompt 1: the final answer had 5,508 tokens" in notes
    assert "one line comes 40 times: it ran in a loop" in notes and "prompt 2" not in notes


def test_a_model_that_only_announces_the_call_is_named():
    """phi4-mini:3.8b: "I will use the `bench_weather_forecast` tool", 39 tokens, no call."""
    answer = f"To provide the forecast I will use the `{model_bench.bench_weather_tool.NAME}` tool to retrieve the data."
    result = model_bench.ModelResult(model="phi4-mini:3.8b", expected_prompt=3_000, prompts=[
        model_bench.PromptResult(prompt=1, rounds=[(5_311, 3.3, 39)], answer=answer)])
    notes = "\n".join(model_bench.notes_section(model_bench.Bench("t", "v", "s", "", [result])))
    assert "It named the tool in its answer but did not call it" in notes


def test_the_report_says_whether_models_were_unloaded_first():
    cold = model_bench.markdown(model_bench.Bench(started="t", ollama_version="v", system="s", note=""))
    warm = model_bench.markdown(model_bench.Bench(started="t", ollama_version="v", system="s", note="", cold=False))
    assert "after unloading the model (cold start)" in cold
    assert "without unloading the model first (--warm" in warm and "cold start" not in warm
