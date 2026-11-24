"""Watch triggers: a read-only tool as probe, conditions as edges, new
items, changed results, the baseline, and what may not be watched."""

import asyncio

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.forge.tools import get_all_tools_map, ollama_tool
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_store, trigger_watch
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.input_resolver_service import TemplateResolveError
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService, TriggerSetupError
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig

PROBE = {"data": {}, "calls": 0, "fail": None}
KEY = ("p1", "watched", "w")


@ollama_tool(name="probe_tool", description="Returns what the test set.", read_only=True)
def probe_tool(_json_output: bool = False):
    PROBE["calls"] += 1
    if PROBE["fail"]:
        raise RuntimeError(PROBE["fail"])
    return PROBE["data"]


@pytest.fixture(autouse=True)
def tools(monkeypatch):
    PROBE.update(data={}, calls=0, fail=None)
    tools = {**get_all_tools_map(), "probe_tool": probe_tool}
    monkeypatch.setattr(trigger_watch, "get_all_tools_map", lambda: tools)


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


@pytest.fixture
def started(monkeypatch):
    calls = []

    async def start(project, flow_id, request):
        calls.append(request.inputs)
        run = FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id="s",
                           status=FlowRunStatus.RUNNING)
        repo.save_run(project.db_path, run, run.model_dump_json())
        return run

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def finish_runs(project, started):
    for number in range(1, len(started) + 1):
        run = FlowRunState(execution_id=f"run-{number}", flow_id="watched", session_id="s",
                           status=FlowRunStatus.COMPLETED)
        repo.save_run(project.db_path, run, run.model_dump_json())


def trigger_of(watch, inputs=None):
    return FlowConfig(id="f", name="f", steps=[], triggers=[{"id": "w", "watch": watch, "inputs": inputs or {}}]).triggers[0]


def write_flow(project, watch_yaml, inputs_yaml=""):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "watched.md").write_text(
        f"---\nname: watched\ntriggers:\n  - id: w\n    watch:\n{watch_yaml}{inputs_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )
    return FlowLoaderService().load_flow_by_id("watched", project.path).triggers[0]


def looks(project, trigger, values, between=None):
    """Switches on, then one look per value (PROBE data); `between` runs
    after each look (e.g. finishing the runs)."""
    # Switched on in the DB only: no loop of its own, every look is the test's
    trigger_store.set_enabled(project.db_path, "watched", "w", True, service_module.now_utc())
    trigger_store.reset(project.db_path, "watched", "w")

    async def main():
        service = TriggerService()
        for value in values:
            PROBE["data"] = value
            await service._look_watch(KEY, project, "watched", trigger)
            if between:
                between()
        return service
    return asyncio.run(main())


# --- evaluation --------------------------------------------------------------------------------------

def test_what_counts_as_an_event():
    change = trigger_watch.evaluate(trigger_of({"tool": "probe_tool"}), {"v": 1})
    assert [c.key for c in change.candidates] == [change.digest]
    low = trigger_of({"tool": "probe_tool", "when": "data.quantity < 10"})
    assert [(c.key, c.fires) for c in trigger_watch.evaluate(low, {"quantity": 5}).candidates] == [("condition", True)]
    assert trigger_watch.evaluate(low, {"quantity": 50}).candidates[0].fires is False
    entries = trigger_of({"tool": "probe_tool", "items": "data.entries", "once_per": "item.id",
                          "when": "item.priority == 'high'"})
    look = trigger_watch.evaluate(entries, {"entries": [{"id": 1, "priority": "high"}, {"id": 2, "priority": "low"}]})
    assert [(c.key, c.fires) for c in look.candidates] == [("1", True), ("2", False)]
    assert trigger_watch.evaluate(trigger_of({"tool": "probe_tool", "items": "data"}), [{"a": 1}]).candidates[0].key == '{"a": 1}'


def test_expressions_that_do_not_fit_the_data():
    with pytest.raises(ValueError, match="not a list"):
        trigger_watch.evaluate(trigger_of({"tool": "probe_tool", "items": "data.entries"}), {"entries": 3})
    with pytest.raises(TemplateResolveError, match="watch.when"):
        trigger_watch.evaluate(trigger_of({"tool": "probe_tool", "when": "data.missing < 10"}), {"quantity": 1})


def test_inputs_are_filled_from_the_look():
    trigger = trigger_of({"tool": "probe_tool"}, {"article": "{{ data.id }}", "note": "Low: {{ data.quantity }}",
                                                   "fixed": 7})
    assert trigger_watch.run_inputs(trigger, {"data": {"id": 4711, "quantity": 3}}) == {
        "article": 4711, "note": "Low: 3", "fixed": 7}


# --- the check ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("watch, message", [
    ({"tool": "nope"}, "there is no tool 'nope'"),
    ({"tool": "imap_move_email"}, "not a read-only tool"),
    ({"tool": "start_flow"}, "not a read-only tool"),
    ({"tool": "generic_api_request", "args": {"url": "https://x", "method": "POST"}}, "needs approval"),
    ({"tool": "probe_tool", "when": "data.x <"}, "watch.when"),
])
def test_what_may_not_be_watched(project, watch, message):
    config = FlowConfig(id="f", name="f", steps=[], triggers=[{"watch": watch}])
    problems = [p.message for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]
    assert problems and message in problems[0]


def test_get_requests_and_input_names(project):
    def problems(inputs):
        config = FlowConfig(id="f", name="f", steps=[], inputs=[{"name": "article", "required": True}],
                            triggers=[{"watch": {"tool": "generic_api_request", "args": {"url": "https://x"}},
                                       "inputs": inputs}])
        return [p.message for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]

    assert problems({"article": "{{ data.id }}"}) == []
    assert "unknown field(s) artcle" in problems({"artcle": "{{ data.id }}", "article": "x"})[0]
    assert "'article' is required" in problems({})[0]


# --- the service -------------------------------------------------------------------------------------

def test_a_condition_fires_once_until_it_was_false(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n      when: data.quantity < 10\n",
                         "    inputs:\n      quantity: '{{ data.quantity }}'\n")
    looks(project, trigger, [{"quantity": 20}, {"quantity": 5}, {"quantity": 4}, {"quantity": 20}, {"quantity": 3}],
          between=lambda: finish_runs(project, started))
    assert started == [{"quantity": 5}, {"quantity": 3}]


def test_a_condition_that_holds_when_switched_on_fires(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n      when: data.quantity < 10\n")
    looks(project, trigger, [{"quantity": 2}])
    assert len(started) == 1


def test_new_items_after_the_baseline_one_after_the_other(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n      items: data.entries\n      once_per: item.id\n",
                         "    inputs:\n      title: '{{ item.title }}'\n")
    old = [{"id": 1, "title": "old"}]
    new = old + [{"id": 2, "title": "two"}, {"id": 3, "title": "three"}]

    service = looks(project, trigger, [{"entries": old}, {"entries": new}])
    assert started == [{"title": "two"}] and service._waiting[KEY] == 1  # three waits for the first run
    finish_runs(project, started)

    async def again():
        PROBE["data"] = {"entries": new}
        await service._look_watch(KEY, project, "watched", trigger)
    asyncio.run(again())
    assert started == [{"title": "two"}, {"title": "three"}]
    fires = trigger_store.recent(project.db_path, "watched")["w"]
    assert [f.subject for f in fires] == ["3", "2"]


def test_a_changed_result(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n", "    inputs:\n      page: '{{ data.text }}'\n")
    looks(project, trigger, [{"text": "A"}, {"text": "A"}, {"text": "B"}, {"text": "A"}],
          between=lambda: finish_runs(project, started))
    assert started == [{"page": "B"}, {"page": "A"}]  # the first A is the baseline; back to A is a change too


def test_a_change_is_fired_once_by_two_processes(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n")
    looks(project, trigger, [{"v": 1}])  # baseline

    async def both():
        PROBE["data"] = {"v": 2}
        await asyncio.gather(TriggerService()._look_watch(KEY, project, "watched", trigger),
                             TriggerService()._look_watch(KEY, project, "watched", trigger))

    asyncio.run(both())
    assert len(started) == 1


def test_fire_now_says_what_the_tool_returned(project, started):
    write_flow(project, "      tool: probe_tool\n      when: data.quantity < 10\n")
    PROBE["data"] = {"quantity": 50}
    quiet = asyncio.run(TriggerService().fire_now(project, "watched", "w"))
    assert quiet.outcome == "skipped" and "the condition does not hold" in quiet.reason
    assert '{"quantity": 50}' in quiet.reason
    PROBE["data"] = {"quantity": 1}
    fired = asyncio.run(TriggerService().fire_now(project, "watched", "w"))
    assert fired.outcome == "started" and fired.manual


def test_a_writing_tool_cannot_be_switched_on(project):
    write_flow(project, "      tool: imap_move_email\n")
    with pytest.raises(TriggerSetupError, match="not a read-only tool"):
        asyncio.run(TriggerService().set_enabled(project, "watched", "w", True))


def test_a_failing_look_is_shown(project, started):
    trigger = write_flow(project, "      tool: probe_tool\n")
    PROBE["fail"] = "the API is down"

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "watched", "w", True)
        for _ in range(1000):  # the loop's first look (up to 10 s on a slow machine)
            if service._looks.get(KEY):
                break
            await asyncio.sleep(0.01)
        infos = await service.list(project, "watched")
        await service.stop()
        return infos

    info = asyncio.run(main())[0]
    assert info.enabled and "the API is down" in info.last_error and info.poll == "15m"


def test_waiting_items_start_when_the_previous_run_ended_without_a_new_look(project, started):
    """Three new files of list_files: one run per look and 15 minutes
    between looks was one file per quarter of an hour."""
    trigger = write_flow(project, "      tool: probe_tool\n      items: data.entries\n      once_per: item.id\n",
                         "    inputs:\n      title: '{{ item.title }}'\n")
    new = [{"id": n, "title": t} for n, t in ((1, "a"), (2, "b"), (3, "c"))]
    service = looks(project, trigger, [{"entries": []}, {"entries": new}])
    assert started == [{"title": "a"}] and service._waiting[KEY] == 2
    calls = PROBE["calls"]

    async def ended_then_check():
        finish_runs(project, started)
        await service._fire_pending(KEY, project, "watched", trigger)

    asyncio.run(ended_then_check())
    asyncio.run(ended_then_check())
    assert started == [{"title": "a"}, {"title": "b"}, {"title": "c"}] and service._waiting[KEY] == 0
    assert PROBE["calls"] == calls  # the tool was not called again


def test_fire_now_takes_the_next_new_item(project, started):
    """Each click the next one, counted as seen, as on a look; the same
    first item every time looked like a broken trigger."""
    trigger = write_flow(project, "      tool: probe_tool\n      items: data.entries\n      once_per: item.id\n",
                         "    inputs:\n      title: '{{ item.title }}'\n")
    PROBE["data"] = {"entries": [{"id": 1, "title": "a"}, {"id": 2, "title": "b"}]}

    def fire():
        info = asyncio.run(TriggerService().fire_now(project, "watched", "w"))
        finish_runs(project, started)
        return info

    first, second, third = fire(), fire(), fire()
    assert started == [{"title": "a"}, {"title": "b"}] and first.manual and second.outcome == "started"
    assert third.outcome == "skipped" and "no new item (2 seen)" in third.reason
    # A look after them starts nothing again
    looks_service = TriggerService()
    trigger_store.set_enabled(project.db_path, "watched", "w", True, service_module.now_utc())
    asyncio.run(looks_service._look_watch(KEY, project, "watched", trigger))
    asyncio.run(looks_service._look_watch(KEY, project, "watched", trigger))
    assert len(started) == 2
