"""'after' triggers: a flow starts when a run of another ends (chaining,
error flows), found in the project DB, with a guard against loops."""

import asyncio
from datetime import timedelta

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_store
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig

KEY = ("p1", "follow", "t")


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


@pytest.fixture
def started(monkeypatch):
    calls = []

    async def start(project, flow_id, request):
        calls.append(request)
        run = FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id=request.session_id or "s",
                           status=FlowRunStatus.RUNNING)
        repo.save_run(project.db_path, run, run.model_dump_json())
        return run

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def write_flow(project, name, trigger_yaml=""):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    triggers = f"triggers:\n  - id: t\n{trigger_yaml}" if trigger_yaml else ""
    (project.flows_dir / f"{name}.md").write_text(
        f"---\nname: {name}\n{triggers}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )
    return FlowLoaderService().load_flow_by_id(name, project.path)


def ended(project, number, flow_id="invoice", status=FlowRunStatus.COMPLETED, chain=(), output=None,
          session="inv-session", after_seconds=1):
    run = FlowRunState(execution_id=f"src-{number}", flow_id=flow_id, session_id=session, status=status,
                       output=output, error="boom" if status is FlowRunStatus.FAILED else None, chain=list(chain))
    run.updated_at = service_module.now_utc() + timedelta(seconds=after_seconds + number)
    repo.save_run(project.db_path, run, run.model_dump_json())
    return run


def switch_on(project):
    trigger_store.set_enabled(project.db_path, "follow", "t", True, service_module.now_utc())
    trigger_store.reset(project.db_path, "follow", "t")


def look(project, trigger, service=None):
    service = service or TriggerService()
    asyncio.run(service._look_runs(KEY, project, "follow", trigger))
    return service


# --- the field and the check ------------------------------------------------------------------------

def test_after_fields():
    config = FlowConfig(id="f", name="f", steps=[], triggers=[
        {"after": "invoice"}, {"after": "*", "status": "failed"}, {"after": "x", "status": ["failed", "any"]}])
    assert [t.statuses for t in config.triggers] == [["completed"], ["failed"], ["completed", "failed", "cancelled"]]
    with pytest.raises(ValueError, match="status: done"):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"after": "x", "status": "done"}])
    with pytest.raises(ValueError, match="belong to an 'after' trigger"):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"every": "1h", "share_session": True}])


def test_check_wants_another_existing_flow(project):
    write_flow(project, "invoice")

    def problems(after):
        config = FlowConfig(id="follow", name="f", steps=[], triggers=[{"after": after}])
        return [p.message for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]

    assert problems("invoice") == [] and problems("*") == []
    assert "there is no flow 'nope'" in problems("nope")[0]
    assert "cannot start after itself" in problems("follow")[0]


# --- the service -------------------------------------------------------------------------------------

def test_a_completed_run_starts_the_flow_with_its_output(project, started):
    write_flow(project, "invoice")
    trigger = write_flow(project, "follow", "    after: invoice\n    inputs:\n      pdf: '{{ run.output.file }}'\n"
                                            "      from_run: '{{ run.execution_id }}'\n").triggers[0]
    ended(project, 0, after_seconds=-60)  # ended before switching on
    switch_on(project)
    service = look(project, trigger)  # the baseline
    ended(project, 1, output={"file": "invoice-4711.pdf"})
    ended(project, 2, status=FlowRunStatus.FAILED)  # does not count (completed only)
    look(project, trigger, service)
    assert [r.inputs for r in started] == [{"pdf": "invoice-4711.pdf", "from_run": "src-1"}]
    assert started[0].chain == ["invoice"] and started[0].session_id is None
    assert trigger_store.recent(project.db_path, "follow")["t"][0].subject == "invoice completed (src-1)"


def test_an_error_flow_for_all_other_flows(project, started):
    write_flow(project, "invoice")
    trigger = write_flow(project, "follow", "    after: '*'\n    status: failed\n    inputs:\n"
                                            "      failed_flow: '{{ run.flow_id }}'\n      error: '{{ run.error }}'\n").triggers[0]
    switch_on(project)
    service = look(project, trigger)
    ended(project, 1, status=FlowRunStatus.FAILED)
    ended(project, 2, flow_id="follow", status=FlowRunStatus.FAILED)  # its own failure: not itself
    ended(project, 3, status=FlowRunStatus.COMPLETED)
    look(project, trigger, service)
    assert [r.inputs for r in started] == [{"failed_flow": "invoice", "error": "boom"}]


def test_loops_and_long_chains_stop(project, started):
    write_flow(project, "invoice")
    trigger = write_flow(project, "follow", "    after: '*'\n    status: any\n").triggers[0]
    switch_on(project)
    service = look(project, trigger)
    ended(project, 1, chain=["follow"])  # invoice was started after follow: follow again would loop
    ended(project, 2, chain=["a", "b", "c", "d", "e"])
    look(project, trigger, service)
    fires = {f.subject: f for f in trigger_store.recent(project.db_path, "follow", limit=10)["t"]}
    assert started == []
    assert "Loop" in fires["invoice completed (src-1)"].reason
    assert "longer than 5" in fires["invoice completed (src-2)"].reason


def test_share_session_and_one_after_the_other(project, started):
    write_flow(project, "invoice")
    trigger = write_flow(project, "follow", "    after: invoice\n    share_session: true\n").triggers[0]
    switch_on(project)
    service = look(project, trigger)
    ended(project, 1, session="first")
    ended(project, 2, session="second")
    look(project, trigger, service)
    assert [r.session_id for r in started] == ["first"] and service._waiting[KEY] == 1
    done = FlowRunState(execution_id="run-1", flow_id="follow", session_id="first", status=FlowRunStatus.COMPLETED)
    repo.save_run(project.db_path, done, done.model_dump_json())
    look(project, trigger, service)
    assert [r.session_id for r in started] == ["first", "second"]


def test_the_cursor_moves_past_ends_taken_elsewhere(project, started):
    write_flow(project, "invoice")
    trigger = write_flow(project, "follow", "    after: invoice\n").triggers[0]
    switch_on(project)
    service = look(project, trigger)
    taken = [ended(project, n) for n in range(1, 4)]
    for run in taken:  # another process handled them
        trigger_store.claim_file(project.db_path, "follow", "t", service._end_key(run))
    look(project, trigger, service)
    cursor = trigger_store.states(project.db_path)[("follow", "t")].cursor
    assert started == [] and cursor == taken[-1].updated_at.isoformat()


def test_fire_now_uses_the_newest_matching_run(project, started):
    write_flow(project, "invoice")
    write_flow(project, "follow", "    after: invoice\n")
    empty = asyncio.run(TriggerService().fire_now(project, "follow", "t"))
    assert empty.outcome == "skipped" and "No run of 'invoice' has ended completed yet" in empty.reason
    ended(project, 1)
    ended(project, 2)
    info = asyncio.run(TriggerService().fire_now(project, "follow", "t"))
    assert info.outcome == "started" and info.manual and info.subject == "invoice completed (src-2)"


def test_a_real_run_records_its_chain(project):
    """The chain goes from the request into the stored run (and on to the next)."""
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
    from visual_agent_forge.schemas.flow_runs import FlowRunRequest

    write_flow(project, "invoice")

    async def run():
        manager = FlowRunManager()
        started_run = await manager.start(project, "invoice", FlowRunRequest(chain=["a"]))
        await manager.wait(started_run.execution_id)
        return await manager.get(project, started_run.execution_id)

    finished = asyncio.run(run())
    assert finished.status is FlowRunStatus.COMPLETED and finished.chain == ["a"]
