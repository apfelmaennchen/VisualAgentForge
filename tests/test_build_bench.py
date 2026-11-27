"""vaf bench-build without a model: a builder whose first draft has a
wrong tool name and whose correction fixes it; the report counts the
rounds and the errors, the flow and its run record are kept."""

import asyncio

import pytest

from tool_helpers import workbench  # noqa: F401  (fixture)
from visual_agent_forge.backend.services import build_bench, model_bench
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.schemas.flows import StepType

FLOW = """---
name: Payment reminders
inputs:
  - name: file
    type: text
steps:
  - id: rows
    type: tool
    tool: {tool}
    inputs:
      file_path: "{{{{ inputs.file }}}}"
---
"""


class Builder(BaseStepHandler):
    def __init__(self) -> None:
        self.calls = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(step.task_id)
        tool = "analyze_tabular_fil" if step.task_id == "vaf_draft_flow" else "analyze_tabular_file"
        return f"````markdown\n{FLOW.format(tool=tool)}````\n"


@pytest.fixture
def no_ollama(monkeypatch):
    monkeypatch.setattr(model_bench, "ollama_version", lambda client: "test")
    monkeypatch.setattr(model_bench, "unload", lambda client, model: None)


def test_a_build_is_measured_round_by_round(tmp_path, no_ollama):
    executor, builder = FlowExecutorService(), Builder()
    executor.register_custom_handler(StepType.AGENT, builder)
    out = tmp_path / "out"
    bench = asyncio.run(build_bench.run(["m:1"], tmp_path / "work", out, ["reminders"], executor=executor))

    result = bench.results[0]
    assert builder.calls == ["vaf_draft_flow", "vaf_correct_flow"]
    assert result.status == "completed" and [r.step for r in result.rounds] == ["draft", "correction_1"]
    assert result.rounds[0].errors >= 1 and result.rounds[1].errors == 0
    # The trial read the CSV the bench put into the work folder
    assert "analyze_tabular_file" in result.trial and "failed" not in result.trial
    assert (out / result.flow_file).read_text().startswith("````markdown")
    assert (out / result.record_file).read_text().startswith("# Run record: Build a flow")

    report = build_bench.markdown(bench)
    assert "| m:1 | reminders | completed |" in report and "| ✔ 0 errors | ✔ ran |" in report
    assert build_bench.save(bench, out).is_file() and (out / "report.json").is_file()


def test_unknown_tasks_are_named():
    with pytest.raises(ValueError, match="Tasks: sources, reminders, minutes"):
        build_bench.task_ids("sources,poems")


def test_the_command_takes_models_tasks_and_a_reviewer():
    from visual_agent_forge.cli import build_parser

    args = build_parser().parse_args(["bench-build", "qwen3.8:27b", "gemma4:26b", "--task", "sources",
                                      "--reviewer", "gemma4:26b", "--option", "think=false",
                                      "--reviewer-option", "temperature=0.2"])
    assert args.models == ["qwen3.8:27b", "gemma4:26b"] and args.task == "sources"
    assert args.reviewer == "gemma4:26b" and args.option == [("think", False)]
    assert args.reviewer_option == [("temperature", 0.2)]


@pytest.mark.parametrize("line, failed", [
    ("Trial run with the example inputs: step 'pick' failed: no column 'due'", True),
    ("Trial run with the example inputs: ran for real: websearch × 2; failed and kept as error entries by the "
     "loop's on_error: scrape × 4", False),
])
def test_collected_failures_are_no_failed_trial(line, failed):
    assert build_bench.trial_failed(line) is failed


def test_a_request_hides_the_example_made_from_it(tmp_path, monkeypatch):
    """The sources request is the example flow Collect sources: a builder
    that finds it in its building blocks copies it, so the bench's project
    has neither the flow nor its agent and task."""
    hidden = []

    async def build_one(project, model, task, review, out, progress, executor):
        hidden.extend(name for name in task.hide if not (tmp_path / "bench" / name).exists())
        return build_bench.BuildResult(model=model, task=task.id)

    monkeypatch.setattr(build_bench, "build_one", build_one)
    monkeypatch.setattr(build_bench, "write_builtin_agent", lambda *a, **k: None)
    monkeypatch.setattr(model_bench, "ollama_client", _NoClient)
    monkeypatch.setattr(model_bench, "ollama_version", lambda client: "test")
    monkeypatch.setattr(model_bench, "unload", lambda client, model: None)
    asyncio.run(build_bench.run(["m"], tmp_path, tmp_path / "out", ["sources"]))
    assert sorted(hidden) == ["agents/source_rater.md", "flows/collect_sources.md", "tasks/rate_source.md"]
    assert (tmp_path / "bench" / "flows").is_dir()


def test_the_reviewer_keeps_its_own_options(tmp_path, monkeypatch):
    """--option is the builder's (think and sampling for its model); the
    reviewer gets --reviewer-option only, else its file's think: false."""
    written = {}

    async def build_one(project, model, task, review, out, progress, executor):
        return build_bench.BuildResult(model=model, task=task.id)

    monkeypatch.setattr(build_bench, "build_one", build_one)
    monkeypatch.setattr(build_bench, "write_builtin_agent",
                        lambda project, agent, model, options: written.__setitem__(agent, (model, options)))
    monkeypatch.setattr(model_bench, "ollama_client", _NoClient)
    monkeypatch.setattr(model_bench, "ollama_version", lambda client: "test")
    monkeypatch.setattr(model_bench, "unload", lambda client, model: None)
    asyncio.run(build_bench.run(["inkling-2-mini"], tmp_path, tmp_path / "out", ["reminders"],
                                reviewer="qwen3.8:27b", options={"think": "medium", "temperature": 1.0}))
    assert written == {build_bench.REVIEWER: ("qwen3.8:27b", {}),
                       build_bench.BUILDER: ("inkling-2-mini", {"think": "medium", "temperature": 1.0})}


class _NoClient:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False


def test_the_minutes_task_brings_its_transcript():
    """A made-up meeting with the traps the request does not spell out."""
    task = build_bench.TASKS["minutes"]
    text = task.files["besprechung.txt"]
    assert task.example_inputs == "file: besprechung.txt" and "bis nächsten Freitag" in text
    assert "müsste mal jemand prüfen" in text and "Das Angebot geht dann wie besprochen über mich raus" in text



def test_the_long_meeting_is_test_material_with_its_traps():
    """Not a bench task: the minutes flow is the same for a long meeting,
    only its input grows. The flow and a chat run on it."""
    from pathlib import Path

    text = (Path(build_bench.__file__).parent / "bench_data" / "besprechung_lang.txt").read_text(encoding="utf-8")
    assert "minutes_long" not in build_bench.TASKS and len(text.split()) > 3_500
    assert "realistisch ist der 27. November" in text and "macht den Backup-Test bis zum 20. November" in text
    assert "übernimmst du die Schätzung für den Webshop von Grün" in text and "Ich würde das gern übernehmen" in text


def test_the_series_continues_the_long_meeting():
    """Two weekly meetings after the long one: last week's tasks done,
    moved, dropped, taken on."""
    from pathlib import Path

    data = Path(build_bench.__file__).parent / "bench_data"
    second = (data / "serie_2.txt").read_text(encoding="utf-8")
    third = (data / "serie_3.txt").read_text(encoding="utf-8")
    assert "Realistisch ist jetzt der 4. Dezember" in second and "Den Post machen wir also nicht" in second
    assert "Dann übernimmst du die Datenschutzerklärung, Emil" in second
    assert "Das übernehme ich, das gehört ja zum Stand" in third and "Das streiche ich" in third


def test_a_meeting_of_another_kind():
    """A Gemini transcript in another form: a corrected date, a task
    declined and handed to someone who joined late."""
    from pathlib import Path

    text = (Path(build_bench.__file__).parent / "bench_data" / "strategie_meeting.txt").read_text(encoding="utf-8")
    assert "Lass uns lieber Montagvormittag festhalten" in text and "Da bin ich der Falsche" in text
    assert "Ich stelle euch den Entwurf bis Freitagmittag ins interne Dokumenten-Portal" in text
    crm = (Path(build_bench.__file__).parent / "bench_data" / "crm_meeting.txt").read_text(encoding="utf-8")
    assert "falls die Agentur bis morgen früh nicht liefert" in crm and "temporär gesperrt" in crm


def test_sources_searches_and_reads_a_fixed_web(workbench):  # noqa: F811
    """Live hits change and can all want a captcha (2026-11-26: the trial
    read nothing, and a flow that lost its URLs passed). The bench's web is
    fixed: the example queries give five hits after the duplicate, a
    paywall that fails and a landing page under 2,000 characters among
    them; outside the bench the real tools are back."""
    from tool_helpers import run_tool
    from visual_agent_forge.backend.forge.tools.library import ddgs_websearch_tool, trafilatura_tool
    from visual_agent_forge.backend.forge.tools.library.flow_tools import check_flow_draft
    from visual_agent_forge.backend.services import bench_web
    from visual_agent_forge.backend.services.build_bench import TASKS

    draft = """---
name: pages
inputs:
  - name: queries
    type: list
steps:
  - id: search
    type: loop
    over: "{{ inputs.queries }}"
    item_var: q
    steps:
      - id: hits
        type: tool
        tool: websearch
        inputs:
          query: "{{ q }}"
          max_results: 8
  - id: unique
    type: script
    script: unique
    inputs:
      found: "{{ steps.search }}"
  - id: read
    type: loop
    over: "{{ steps.unique }}"
    item_var: hit
    on_error: collect
    steps:
      - id: page
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ hit.url }}"
          max_chars: 8000
  - id: long
    type: script
    script: long
    inputs:
      hits: "{{ steps.unique }}"
      texts: "{{ steps.read }}"
---

```python
def unique(found):
    seen, out = set(), []
    for result in found:
        for r in result["results"]:
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append(r)
    return out

def long(hits, texts):
    kept = [h["url"] for h, t in zip(hits, texts) if isinstance(t, str) and len(t) >= 2000]
    if len(kept) != 3:
        raise ValueError(f"kept {len(kept)} of {len(hits)}: {kept}")
    return kept
```
"""
    queries = TASKS["sources"].example_inputs.split("queries: ", 1)[1].split("\n", 1)[0]
    real = (ddgs_websearch_tool.DDGS, trafilatura_tool.fetch_page)
    with bench_web.fixed_web():
        result = run_tool(check_flow_draft, workbench.project, json_output=True,
                          flow_text=f"````markdown\n{draft}````\n", example_inputs=f"queries: {queries}").data
    assert result["errors"] == 0, result["report"]
    assert "websearch × 2" in result["trial"] and "scrape_website × 5" in result["trial"], result["trial"]
    assert "failed and kept as error entries by the loop's on_error: page" in result["trial"]
    assert (ddgs_websearch_tool.DDGS, trafilatura_tool.fetch_page) == real
