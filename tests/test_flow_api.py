"""API tests for /flows: run lifecycle, persistence and the SSE stream."""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import EchoHandler, make_project
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.flows.flow_executor_service import (
    FlowExecutorService,
)
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
from visual_agent_forge.schemas.flow_runs import FlowStreamEventAdapter
from visual_agent_forge.schemas.flows import StepType

FLOW_MD = """---
# comment that must not matter
id: frontmatter_id_differs
name: Demo Flow
steps:
  - id: first
    type: agent
    agent_id: a
    task_id: t
    inputs:
      topic: "{{ topic }}"
  - id: second
    type: agent
    agent_id: a
    task_id: t
    inputs:
      prev: "{{ steps.first.topic }}"
---
Docs body.
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    (tmp_path / "flows").mkdir()
    (tmp_path / "flows" / "demo.md").write_text(FLOW_MD, encoding="utf-8")

    executor = FlowExecutorService()
    echo = EchoHandler()
    executor.register_custom_handler(StepType.AGENT, echo)
    manager = FlowRunManager(executor=executor)
    monkeypatch.setattr(flows_endpoint, "manager", manager)

    app = FastAPI()
    app.include_router(flows_endpoint.router, prefix="/flows")
    app.dependency_overrides[get_current_project] = lambda: project
    return app, manager, echo, project


def call(app, method, url, **kwargs):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.request(method, url, **kwargs)

    return asyncio.run(run())


def parse_sse(text):
    return [
        FlowStreamEventAdapter.validate_json(line[5:].strip())
        for line in text.splitlines()
        if line.startswith("data:")
    ]


def test_list_and_get_flow_use_file_name_as_id(env):
    app, *_ = env
    listed = call(app, "GET", "/flows").json()
    # Build a flow is built in: listed, marked
    assert [(f["id"], f["builtin"]) for f in listed] == [("demo", False), ("vaf_build_flow", True)]
    assert listed[0]["name"] == "Demo Flow"
    assert call(app, "GET", "/flows/demo").json()["config"]["steps"][0]["id"] == "first"
    assert call(app, "GET", "/flows/nope").status_code == 404
    assert call(app, "GET", "/flows/..%2Fsecret").status_code == 404


def test_run_completes_is_persisted_and_streams_snapshot(env):
    app, manager, echo, project = env

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            echo.gate = asyncio.Event()
            res = await c.post("/flows/demo/run", json={"inputs": {"topic": "tesa"}, "skip_checks": True})
            assert res.status_code == 202
            run_id = res.json()["execution_id"]
            assert res.json()["status"] == "running"

            stream = asyncio.create_task(c.get(f"/flows/executions/{run_id}/stream"))
            await asyncio.sleep(0.1)
            echo.gate.set()
            events = parse_sse((await stream).text)

            state = (await c.get(f"/flows/executions/{run_id}")).json()
            runs = (await c.get("/flows/executions", params={"flow_id": "demo"})).json()
            return run_id, events, state, runs

    run_id, events, state, runs = asyncio.run(scenario())

    assert events[0].type == "snapshot"
    assert events[-1].type == "stop" and events[-1].status.value == "completed"
    step_events = [(e.step.path, e.step.status.value) for e in events if e.type == "step"]
    assert ("second", "completed") in step_events
    assert state["status"] == "completed"
    assert state["results"]["second"]["prev"] == "tesa"
    assert [r["execution_id"] for r in runs] == [run_id]

    # Survives a "restart": a fresh manager loads the run from SQLite
    fresh = FlowRunManager(executor=manager.executor)
    loaded = asyncio.run(fresh.get(project, run_id))
    assert loaded.status.value == "completed"
    assert loaded.results == state["results"]


def test_stream_of_finished_run_is_snapshot_plus_stop(env):
    app, manager, echo, project = env

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            run_id = (await c.post("/flows/demo/run", json={"inputs": {"topic": "x"}, "skip_checks": True})).json()["execution_id"]
            while manager.is_active(run_id):
                await asyncio.sleep(0.01)
            return parse_sse((await c.get(f"/flows/executions/{run_id}/stream")).text)

    events = asyncio.run(scenario())
    assert [e.type for e in events] == ["snapshot", "stop"]
    assert events[0].run.status.value == "completed"
    assert events[1].status.value == "completed"


def test_failure_resume_restart_and_cancel(env):
    app, manager, echo, project = env

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            async def wait_idle(run_id):
                for _ in range(100):
                    if not manager.is_active(run_id):
                        return (await c.get(f"/flows/executions/{run_id}")).json()
                    await asyncio.sleep(0.01)
                raise AssertionError("run did not finish")

            echo.fail_paths = {"second"}
            run_id = (await c.post("/flows/demo/run", json={"inputs": {"topic": "x"}, "skip_checks": True})).json()["execution_id"]
            failed = await wait_idle(run_id)

            echo.fail_paths = set()
            assert (await c.post(f"/flows/executions/{run_id}/resume")).status_code == 202
            resumed = await wait_idle(run_id)

            conflict = await c.post(f"/flows/executions/{run_id}/resume")

            echo.calls.clear()
            res = await c.post(f"/flows/executions/{run_id}/restart", json={"step_id": "second"})
            assert res.status_code == 202
            restarted = await wait_idle(run_id)
            restarted_calls = [p for p, _ in echo.calls]

            echo.gate = asyncio.Event()
            run2 = (await c.post("/flows/demo/run", json={"inputs": {"topic": "x"}, "skip_checks": True})).json()["execution_id"]
            await asyncio.sleep(0.05)
            cancelled = (await c.post(f"/flows/executions/{run2}/cancel")).json()
            cancelled_state = await wait_idle(run2)
            return failed, resumed, conflict, restarted, restarted_calls, cancelled, cancelled_state

    failed, resumed, conflict, restarted, calls, cancelled, cancelled_state = asyncio.run(scenario())
    assert failed["status"] == "failed" and "second" in failed["error"]
    assert resumed["status"] == "completed"
    assert resumed["steps"]["second"]["attempt"] == 2
    assert conflict.status_code == 409
    assert restarted["status"] == "completed" and calls == ["second"]
    assert cancelled["status"] == "cancelled"
    assert cancelled_state["steps"]["first"]["status"] == "cancelled"


SNEAKED_IN = """  - id: sneaked
    type: agent
    agent_id: a
    task_id: t
    inputs:
      body: "sent before the review"
  - id: review
"""


def test_a_flow_changed_while_its_run_waits_is_not_continued(env):
    app, manager, echo, project = env
    flow_file = project.path / "flows" / "review.md"
    flow_file.write_text(HITL_FLOW_MD, encoding="utf-8")

    async def wait_idle(c, run_id):
        while manager.is_active(run_id):
            await asyncio.sleep(0.01)
        return (await c.get(f"/flows/executions/{run_id}")).json()

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            run_id = (await c.post(
                "/flows/review/run", json={"inputs": {"topic": "tesa"}, "skip_checks": True}
            )).json()["execution_id"]
            await wait_idle(c, run_id)
            answer = {"path": "review", "values": {"decision": "approve", "text": "Fine"}}

            # A step slipped in before the review: the approval is not taken
            flow_file.write_text(HITL_FLOW_MD.replace("  - id: review\n", SNEAKED_IN, 1), encoding="utf-8")
            refused = await c.post(f"/flows/executions/{run_id}/input", json=answer)
            still = await wait_idle(c, run_id)

            # Restarting from a step is the person's choice to use the new version
            echo.calls.clear()
            assert (await c.post(f"/flows/executions/{run_id}/restart",
                                 json={"step_id": "sneaked"})).status_code == 202
            again = await wait_idle(c, run_id)
            calls = [p for p, _ in echo.calls]
            ok = await c.post(f"/flows/executions/{run_id}/input", json=answer)
            done = await wait_idle(c, run_id)
            return refused, still, calls, again, ok, done

    refused, still, calls, again, ok, done = asyncio.run(scenario())
    assert refused.status_code == 409 and "changed after this run started" in refused.json()["detail"]
    assert still["status"] == "awaiting_input" and still["steps"]["review"]["status"] == "awaiting_input"
    assert "sneaked" not in still["steps"]
    assert calls == ["sneaked"] and again["status"] == "awaiting_input"
    assert ok.status_code == 202 and done["status"] == "completed"


def test_a_failed_run_of_a_changed_flow_is_not_resumed(env):
    app, manager, echo, project = env
    flow_file = project.path / "flows" / "demo.md"

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            async def resume():
                response = await c.post(f"/flows/executions/{run_id}/resume")
                while manager.is_active(run_id):
                    await asyncio.sleep(0.01)
                return response

            echo.fail_paths = {"second"}
            run_id = (await c.post("/flows/demo/run", json={"inputs": {"topic": "x"}, "skip_checks": True})).json()["execution_id"]
            while manager.is_active(run_id):
                await asyncio.sleep(0.01)
            # Only the text below the steps changed: resuming is fine
            flow_file.write_text(FLOW_MD.replace("Docs body.", "Docs body, longer."), encoding="utf-8")
            same = await resume()
            flow_file.write_text(FLOW_MD.replace("prev:", "previous:"), encoding="utf-8")
            return same, await resume()

    same, changed = asyncio.run(scenario())
    assert same.status_code == 202
    assert changed.status_code == 409 and "restart it from a step" in changed.json()["detail"]


def test_orphaned_running_run_is_reported_as_interrupted(env):
    app, manager, echo, project = env
    from visual_agent_forge.backend.services.flows import flow_run_repository as repo
    from visual_agent_forge.schemas.flow_runs import FlowRunState

    run = FlowRunState(execution_id="orphan", flow_id="demo", session_id="s")
    repo.save_run(project.db_path, run, run.model_dump_json())
    state = call(app, "GET", "/flows/executions/orphan").json()
    assert state["status"] == "failed"
    assert "Interrupted" in state["error"]


def test_delete_run(env):
    app, manager, echo, project = env

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            echo.gate = asyncio.Event()
            run_id = (await c.post("/flows/demo/run", json={"inputs": {"topic": "x"}, "skip_checks": True})).json()["execution_id"]
            while_running = await c.delete(f"/flows/executions/{run_id}")
            echo.gate.set()
            while manager.is_active(run_id):
                await asyncio.sleep(0.01)
            deleted = await c.delete(f"/flows/executions/{run_id}")
            gone = await c.get(f"/flows/executions/{run_id}")
            return while_running.status_code, deleted.status_code, gone.status_code

    assert asyncio.run(scenario()) == (409, 204, 404)


HITL_FLOW_MD = """---
name: Review
steps:
  - id: draft
    type: agent
    agent_id: a
    task_id: t
    inputs:
      text: "Draft about {{ topic }}"
  - id: review
    type: hitl
    message: "Please review the draft about {{ topic }}."
    show: "{{ steps.draft }}"
    form:
      - name: decision
        type: choice
        options: [approve, reject]
      - name: text
        type: textarea
        default: "{{ steps.draft.text }}"
      - name: urgent
        type: bool
        required: false
  - id: route
    type: condition
    condition: "steps.review.decision == 'approve'"
    then:
      - id: send
        type: agent
        agent_id: a
        task_id: t
        inputs:
          body: "{{ steps.review.text }}"
---
"""


def test_hitl_waits_validates_and_continues(env, caplog):
    caplog.set_level("INFO", logger="vaf")
    app, manager, echo, project = env
    (project.path / "flows" / "review.md").write_text(HITL_FLOW_MD, encoding="utf-8")

    async def wait_idle(run_id):
        while manager.is_active(run_id):
            await asyncio.sleep(0.01)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            run_id = (await c.post(
                "/flows/review/run", json={"inputs": {"topic": "tesa"}, "skip_checks": True}
            )).json()["execution_id"]
            await wait_idle(run_id)
            waiting = (await c.get(f"/flows/executions/{run_id}")).json()

            # resume is not the way to continue; wrong answers are rejected
            resume = await c.post(f"/flows/executions/{run_id}/resume")
            bad_choice = await c.post(f"/flows/executions/{run_id}/input", json={
                "path": "review", "values": {"decision": "maybe", "text": "x"}})
            unknown = await c.post(f"/flows/executions/{run_id}/input", json={
                "path": "review", "values": {"decision": "approve", "text": "x", "oops": 1}})
            wrong_path = await c.post(f"/flows/executions/{run_id}/input", json={
                "path": "draft", "values": {}})

            ok = await c.post(f"/flows/executions/{run_id}/input", json={
                "path": "review", "values": {"decision": "approve", "text": "Edited", "urgent": "true"}})
            await wait_idle(run_id)
            done = (await c.get(f"/flows/executions/{run_id}")).json()
            return waiting, resume, bad_choice, unknown, wrong_path, ok, done

    waiting, resume, bad_choice, unknown, wrong_path, ok, done = asyncio.run(scenario())

    assert waiting["status"] == "awaiting_input"
    step = waiting["steps"]["review"]
    assert step["status"] == "awaiting_input"
    assert step["request"]["message"] == "Please review the draft about tesa."
    assert step["request"]["show"] == {"step": "draft", "text": "Draft about tesa"}
    assert step["request"]["form"][1]["default"] == "Draft about tesa"
    assert "route" not in waiting["steps"]

    assert resume.status_code == 409
    # The answer is logged as a decision (yes/no fields), its text stays in the run
    log = "\n".join(r.getMessage() for r in caplog.records if r.name == "vaf")
    assert "input for step 'review' given (urgent=True)." in log and "Edited" not in log
    assert bad_choice.status_code == 422 and "approve" in bad_choice.json()["detail"]
    assert unknown.status_code == 422 and "oops" in unknown.json()["detail"]
    assert wrong_path.status_code == 409

    assert ok.status_code == 202
    assert done["status"] == "completed"
    assert done["results"]["review"] == {"decision": "approve", "text": "Edited", "urgent": True}
    assert done["steps"]["route.then.send"]["inputs"] == {"body": "Edited"}
    # the draft was not produced twice
    assert [c[0] for c in echo.calls] == ["draft", "route.then.send"]


def test_build_a_flow_is_built_in_and_a_project_copy_replaces_it(env):
    """Like the built-in agents: listed and readable without a file in the
    project; saving makes a copy that replaces it; deleting the copy
    brings the built-in one back."""
    from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint

    app, _, _, project = env
    app.include_router(files_endpoint.router, prefix="/files")
    built_in = call(app, "GET", "/flows/vaf_build_flow").json()
    assert (built_in["builtin"], built_in["overridden"], built_in["file_name"]) == (True, False, "vaf_build_flow.md")
    text = call(app, "GET", "/files/flows/vaf_build_flow.md").text
    assert "DESIGN_CHECKLIST" in text and not (project.flows_dir / "vaf_build_flow.md").exists()
    assert call(app, "GET", "/files/ids/flows").json()["vaf_build_flow"] == "vaf_build_flow.md"
    # Its tasks too
    assert "name: vaf_draft_flow" in call(app, "GET", "/files/tasks/vaf_draft_flow.md").text

    (project.flows_dir / "vaf_build_flow.md").write_text(text.replace("name: Build a flow", "name: My builder"), encoding="utf-8")
    copy = call(app, "GET", "/flows/vaf_build_flow").json()
    assert (copy["name"], copy["builtin"], copy["overridden"]) == ("My builder", True, True)
    assert call(app, "DELETE", "/files/flows/vaf_build_flow.md").status_code == 204
    assert call(app, "GET", "/flows/vaf_build_flow").json()["name"] == "Build a flow"
    # The built-in file itself is not the project's to delete
    assert call(app, "DELETE", "/files/flows/vaf_build_flow.md").status_code == 404
