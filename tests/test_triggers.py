"""Flow triggers: the `triggers:` field, cron and interval arithmetic,
the fire key in the project DB, catch-up and the trigger service."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_schedule, trigger_store
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowCheckFailed
from visual_agent_forge.backend.services.flows.trigger_service import TriggerNotFound, TriggerService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem

UTC = timezone.utc
T0 = datetime(2026, 9, 28, 6, 0, tzinfo=UTC)  # a Monday


def flow(triggers, inputs=None):
    return FlowConfig(id="f", name="f", steps=[], inputs=inputs or [], triggers=triggers)


def write_flow(project, name, triggers_yaml, inputs_yaml=""):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / f"{name}.md").write_text(
        f"---\nname: {name}\n{inputs_yaml}triggers:\n{triggers_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )


# --- the field ------------------------------------------------------------------------------------

def test_trigger_ids_and_kinds():
    config = flow([{"schedule": "0 7 * * 1"}, {"every": "15m"}, {"schedule": "0 8 * * *"},
                   {"id": "night", "every": "1d"}])
    assert [(t.id, t.kind, t.spec) for t in config.triggers] == [
        ("schedule", "schedule", "0 7 * * 1"), ("every", "every", "15m"),
        ("schedule_2", "schedule", "0 8 * * *"), ("night", "every", "1d")]


@pytest.mark.parametrize("trigger, message", [
    ({"every": "30s"}, "not an interval"),
    ({"every": "0m"}, "shortest interval"),
    ({"schedule": "0 7 * *"}, "needs 5 fields"),
    ({"schedule": "0 7 * * 1", "every": "1h"}, "exactly one of"),
    ({}, "exactly one of"),
    ({"every": "1h", "sesion": "x"}, "Extra inputs"),
    ({"every": "1h", "session": "../x"}, "should match pattern"),
    ({"every": "1h", "catch_up": "all"}, "catch_up"),
])
def test_invalid_triggers(trigger, message):
    with pytest.raises(ValueError, match=message):
        flow([trigger])


def test_duplicate_trigger_ids():
    with pytest.raises(ValueError, match="used twice: a"):
        flow([{"id": "a", "every": "1h"}, {"id": "a", "every": "2h"}])


# --- time arithmetic --------------------------------------------------------------------------------

@pytest.mark.parametrize("field, expected", [
    ("1", "mon"), ("0", "sun"), ("7", "sun"), ("1-5", "mon,tue,wed,thu,fri"), ("0,6", "sun,sat"),
    ("*/2", "sun,tue,thu,sat"), ("5-7", "fri,sat,sun"), ("mon-fri", "mon-fri"), ("*", "*")])
def test_weekdays_are_counted_like_cron(field, expected):
    """APScheduler 3 counts from Monday = 0: '1' would be Tuesday."""
    assert trigger_schedule._weekdays(field) == expected


def test_cron_monday_is_monday():
    schedule = trigger_schedule.cron_trigger("0 7 * * 1", "UTC")
    first = trigger_schedule.next_after(schedule, datetime(2026, 9, 30, tzinfo=UTC))
    assert first == datetime(2026, 10, 5, 7, 0, tzinfo=UTC) and first.strftime("%A") == "Monday"


def test_invalid_cron_values():
    with pytest.raises(ValueError, match="'0 25 \\* \\* \\*'"):
        trigger_schedule.cron_trigger("0 25 * * *", "UTC")
    with pytest.raises(ValueError, match="Weekday"):
        trigger_schedule.cron_trigger("0 7 * * 8", "UTC")


def test_latest_missed_slot():
    hourly = trigger_schedule.cron_trigger("0 * * * *", "UTC")
    assert trigger_schedule.latest_missed(hourly, T0, T0 + timedelta(hours=3, minutes=20)) == T0 + timedelta(hours=3)
    assert trigger_schedule.latest_missed(hourly, T0, T0 + timedelta(minutes=59)) is None
    # A slot at `last` itself was handled already
    assert trigger_schedule.latest_missed(hourly, T0, T0) is None
    # Not further back than MAX_CATCH_UP, and fast for every-minute schedules
    minutely = trigger_schedule.cron_trigger("* * * * *", "UTC")
    now = T0 + timedelta(days=60, seconds=30)
    assert trigger_schedule.latest_missed(minutely, T0, now) == now.replace(second=0)


def test_interval_counts_from_switching_on():
    trigger = flow([{"every": "15m"}]).triggers[0]
    anchor = T0 + timedelta(minutes=7)
    schedule = trigger_schedule.make(trigger, anchor, "UTC")
    assert trigger_schedule.next_after(schedule, anchor) == anchor + timedelta(minutes=15)


# --- flow check -------------------------------------------------------------------------------------

def test_flow_check_reports_bad_schedules_and_inputs(tmp_path):
    project = make_project(tmp_path)
    config = flow(
        [{"schedule": "0 25 * * *", "inputs": {"client": "miller"}},
         {"id": "weekly", "every": "1d", "inputs": {"clinet": "miller"}},
         {"id": "ok", "every": "1d", "inputs": {"client": "miller"}}],
        inputs=[{"name": "client", "required": True}],
    )
    problems = [p for p in check_flow(config, project) if p.field and p.field.startswith("triggers.")]
    assert [(p.field, p.severity) for p in problems] == [
        ("triggers.schedule.schedule", "error"), ("triggers.weekly.inputs", "error")]
    assert "Unknown field(s): clinet" in problems[1].message


# --- the fire key -----------------------------------------------------------------------------------

def test_a_slot_is_fired_once(tmp_path):
    db = tmp_path / "project.db"
    trigger_store.set_enabled(db, "f", "t", True, T0)
    first = trigger_store.claim(db, "f", "t", T0 + timedelta(hours=1))
    assert first is not None
    assert trigger_store.claim(db, "f", "t", T0 + timedelta(hours=1)) is None  # another process
    assert trigger_store.states(db)[("f", "t")].last_planned == T0 + timedelta(hours=1)
    # A test fire does not move the schedule
    assert trigger_store.claim(db, "f", "t", T0 + timedelta(hours=5), manual=True) is not None
    assert trigger_store.states(db)[("f", "t")].last_planned == T0 + timedelta(hours=1)


def test_switching_on_starts_counting_now(tmp_path):
    db = tmp_path / "project.db"
    trigger_store.set_enabled(db, "f", "t", True, T0)
    trigger_store.claim(db, "f", "t", T0 + timedelta(hours=1))
    trigger_store.set_enabled(db, "f", "t", False, T0 + timedelta(hours=2))
    state = trigger_store.set_enabled(db, "f", "t", True, T0 + timedelta(days=3))
    assert state.enabled_at == state.last_planned == T0 + timedelta(days=3)


def test_the_log_keeps_the_newest_fires(tmp_path, monkeypatch):
    monkeypatch.setattr(trigger_store, "KEEP_FIRES", 3)
    db = tmp_path / "project.db"
    for hour in range(5):
        fire_id = trigger_store.claim(db, "f", "t", T0 + timedelta(hours=hour))
        trigger_store.finish(db, fire_id, "started", execution_id=f"run-{hour}")
    fires = trigger_store.recent(db, "f", limit=10)["t"]
    assert [f.execution_id for f in fires] == ["run-4", "run-3", "run-2"]
    assert trigger_store.last_started(db, "f", "t") == "run-4"


# --- the service ------------------------------------------------------------------------------------

@pytest.fixture
def started(monkeypatch):
    """Replaces the flow start: records (flow, session, inputs)."""
    calls = []

    async def start(project, flow_id, request):
        calls.append((flow_id, request.session_id, request.inputs))
        return FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id="s")

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def fires(project, flow_id="report"):
    return [(f.outcome, f.reason) for f in trigger_store.recent(project.db_path, flow_id, limit=20).get("t", [])]


def test_fire_starts_the_flow_with_the_triggers_inputs(tmp_path, started):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n    session: weekly\n    inputs: {client: miller}\n")
    trigger = FlowLoaderService().load_flow_by_id("report", tmp_path).triggers[0]
    info = asyncio.run(TriggerService().fire(project, "report", trigger, T0))
    assert info.outcome == "started" and info.execution_id == "run-1"
    assert started == [("report", "weekly", {"client": "miller"})]


def test_a_busy_previous_run_skips_the_fire(tmp_path, started):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n")
    trigger = FlowLoaderService().load_flow_by_id("report", tmp_path).triggers[0]
    service = TriggerService()
    asyncio.run(service.fire(project, "report", trigger, T0))
    run = FlowRunState(execution_id="run-1", flow_id="report", session_id="s", status=FlowRunStatus.AWAITING_INPUT)
    repo.save_run(project.db_path, run, run.model_dump_json())

    skipped = asyncio.run(service.fire(project, "report", trigger, T0 + timedelta(hours=1)))
    assert skipped.outcome == "skipped" and "still waiting for a review" in skipped.reason
    run.status = FlowRunStatus.COMPLETED
    repo.save_run(project.db_path, run, run.model_dump_json())
    assert asyncio.run(service.fire(project, "report", trigger, T0 + timedelta(hours=2))).outcome == "started"
    assert len(started) == 2


def test_a_flow_that_does_not_start_is_logged(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n")
    trigger = FlowLoaderService().load_flow_by_id("report", tmp_path).triggers[0]

    async def start(project, flow_id, request):
        raise FlowCheckFailed([FlowProblem(severity="error", message="Agent 'x' not found")])

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    info = asyncio.run(TriggerService().fire(project, "report", trigger, T0))
    assert info.outcome == "failed" and info.reason == "Flow check: Agent 'x' not found"


def test_two_processes_fire_a_slot_once(tmp_path, started):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n")
    trigger = FlowLoaderService().load_flow_by_id("report", tmp_path).triggers[0]

    async def both():
        return await asyncio.gather(TriggerService().fire(project, "report", trigger, T0),
                                    TriggerService().fire(project, "report", trigger, T0))

    results = asyncio.run(both())
    assert sorted(r is None for r in results) == [False, True] and len(started) == 1


class Clock:
    """A fake wall clock: sleeping jumps to the target."""

    def __init__(self, now):
        self.now = now
        self.sleeps = []

    def time(self):
        return self.now

    async def sleep_until(self, target):
        self.sleeps.append(target)
        if len(self.sleeps) > 3:
            await asyncio.Event().wait()  # stop here, the test cancels
        self.now = target


@pytest.fixture
def clock(monkeypatch):
    fake = Clock(T0)
    monkeypatch.setattr(service_module, "now_utc", fake.time)
    monkeypatch.setattr(service_module, "sleep_until", fake.sleep_until)
    return fake


def run_service(project, clock, until=0.3):
    async def main():
        service = TriggerService()
        await service.reload(project)
        for _ in range(int(until * 100) * 10):  # until the fake clock blocked its fourth sleep
            if len(clock.sleeps) > 3:
                break
            await asyncio.sleep(0.01)
        infos = await service.list(project, "report")
        await service.stop()
        return infos
    return asyncio.run(main())


def test_the_schedule_fires_at_its_planned_times(tmp_path, started, clock):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    schedule: '0 * * * *'\n")
    trigger_store.set_enabled(project.db_path, "report", "t", True, T0 - timedelta(minutes=10))
    run_service(project, clock)
    # 06:00 is due at once (switched on at 05:50), then it sleeps until each next hour
    assert clock.sleeps[:3] == [T0 + timedelta(hours=h) for h in (1, 2, 3)]
    planned = [f.planned_at for f in trigger_store.recent(project.db_path, "report", limit=10)["t"]]
    assert sorted(planned) == [T0 + timedelta(hours=h) for h in (0, 1, 2, 3)]
    assert len(started) == 4


def test_missed_slots_fire_once_on_start(tmp_path, started, clock):
    """VAF was off for five hours: catch_up: last starts the latest slot only."""
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    schedule: '0 * * * *'\n")
    trigger_store.set_enabled(project.db_path, "report", "t", True, T0 - timedelta(hours=5, minutes=10))
    clock.now = T0 + timedelta(minutes=20)
    infos = run_service(project, clock)
    first = trigger_store.recent(project.db_path, "report", limit=10)["t"][-1]
    assert first.planned_at == T0 and first.outcome == "started"
    assert infos[0].enabled and infos[0].next_fire is not None


def test_catch_up_none_records_the_missed_slot_as_skipped(tmp_path, started, clock):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    schedule: '0 * * * *'\n    catch_up: none\n")
    trigger_store.set_enabled(project.db_path, "report", "t", True, T0 - timedelta(hours=5, minutes=10))
    clock.now = T0 + timedelta(minutes=20)
    run_service(project, clock)
    first = trigger_store.recent(project.db_path, "report", limit=10)["t"][-1]
    assert first.planned_at == T0 and first.outcome == "skipped" and "catch_up: none" in first.reason
    assert started[0] is not None and len(started) == 3  # the later, punctual slots run


def test_triggers_are_off_until_switched_on(tmp_path, started, clock):
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n")
    infos = run_service(project, clock, until=0.05)  # nothing to wait for
    assert started == [] and not infos[0].enabled and infos[0].next_fire is None


def test_a_project_without_triggers_is_not_opened(tmp_path, clock):
    project = make_project(tmp_path)
    project.flows_dir.mkdir()
    (project.flows_dir / "plain.md").write_text("---\nname: plain\nsteps: []\n---\n")
    asyncio.run(TriggerService().reload(project))
    assert not project.db_path.exists()


def test_switching_on_via_the_service(tmp_path, started, monkeypatch):
    monkeypatch.setattr(service_module, "now_utc", lambda: T0)  # the clock stands still
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n")

    async def main():
        service = TriggerService()
        info = await service.set_enabled(project, "report", "t", True)
        with pytest.raises(TriggerNotFound):
            await service.set_enabled(project, "report", "nope", True)
        manual = await service.fire_now(project, "report", "t")
        await service.stop()
        return info, manual

    info, manual = asyncio.run(main())
    assert info.enabled and info.next_fire == T0 + timedelta(hours=1)
    assert manual.manual and manual.outcome == "started"


# --- the API ----------------------------------------------------------------------------------------

def test_trigger_endpoints(tmp_path, started, monkeypatch):
    import httpx
    from fastapi import FastAPI

    from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
    from visual_agent_forge.backend.core.project_loader import get_current_project

    monkeypatch.setattr(service_module, "now_utc", lambda: T0)
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    every: 1h\n    inputs: {a: 1}\n")
    service = TriggerService()
    monkeypatch.setattr(flows_endpoint, "trigger_service", service)
    app = FastAPI()
    app.include_router(flows_endpoint.router, prefix="/flows")
    app.dependency_overrides[get_current_project] = lambda: project

    async def calls():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            listed = await client.get("/flows/report/triggers")
            switched = await client.put("/flows/report/triggers/t", json={"enabled": True})
            fired = await client.post("/flows/report/triggers/t/fire")
            missing = await client.put("/flows/report/triggers/nope", json={"enabled": True})
            no_flow = await client.get("/flows/nope/triggers")
        await service.stop()
        return listed, switched, fired, missing, no_flow

    listed, switched, fired, missing, no_flow = asyncio.run(calls())
    assert listed.json()[0]["enabled"] is False and listed.json()[0]["inputs"] == {"a": 1}
    assert switched.json()["enabled"] is True and switched.json()["next_fire"].startswith("2026-09-28T07:00")
    assert fired.json()["outcome"] == "started" and fired.json()["manual"] is True
    assert missing.status_code == 404 and no_flow.status_code == 404


def test_the_dashboard_lists_the_triggers_that_are_on(tmp_path, started, monkeypatch):
    """All flows' switched-on triggers, the next to fire first, also those
    without a time (a mail chat); the ones off only counted."""
    monkeypatch.setattr(service_module, "now_utc", lambda: T0)
    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    schedule: '30 6 * * *'\n  - id: hourly\n    every: 1h\n")
    write_flow(project, "a_inbox", "  - id: drop\n    folder: scans\n")
    trigger_store.set_enabled(project.db_path, "report", "t", True, T0)
    trigger_store.set_enabled(project.db_path, "a_inbox", "drop", True, T0)

    async def main():
        service = TriggerService()
        await service.reload(project)
        for _ in range(500):  # until its task computed the next time
            on, _ = await service.overview(project)
            if any(info.next_fire for info in on):
                break
            await asyncio.sleep(0.01)
        result = await service.overview(project)
        await service.stop()
        return result

    on, off = asyncio.run(main())
    assert [(i.flow_id, i.id, i.next_fire) for i in on] == [
        ("report", "t", T0 + timedelta(minutes=30)), ("a_inbox", "drop", None)]
    assert off == 1


def test_a_faulty_trigger_does_not_block_the_flow(tmp_path):
    """Trigger problems are errors in the check, but a run by hand (or by
    another trigger) still starts."""
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
    from visual_agent_forge.schemas.flow_runs import FlowRunRequest

    project = make_project(tmp_path)
    write_flow(project, "report", "  - id: t\n    schedule: '0 25 * * *'\n")
    config = FlowLoaderService().load_flow_by_id("report", tmp_path)
    assert any(p.field == "triggers.t.schedule" and p.severity == "error" for p in check_flow(config, project))

    async def start():
        manager = FlowRunManager()
        run = await manager.start(project, "report", FlowRunRequest())
        await manager.wait(run.execution_id)
        return await manager.get(project, run.execution_id)

    assert asyncio.run(start()).status == FlowRunStatus.COMPLETED
