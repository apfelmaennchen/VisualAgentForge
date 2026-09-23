"""Frontend logic without a browser: FlowRunStore event handling and the
input-name detection of the flow view."""

import asyncio

from visual_agent_forge.frontend.components.flow_ui.flow_run_store import FlowRunStore
from visual_agent_forge.frontend.components.flow_ui.flow_ui import (
    guess_input_names,
    parse_input_value,
)
from visual_agent_forge.schemas.flow_runs import (
    FlowRunState,
    FlowRunStatus,
    FlowRunStatusEvent,
    FlowSnapshotEvent,
    FlowStepEvent,
    FlowStopEvent,
    StepRunState,
    StepRunStatus,
)
from visual_agent_forge.schemas.flows import FlowConfig
from visual_agent_forge.schemas.job_stream_event import StopEvent, StreamUpdateEvent


class FakeFlows:
    def __init__(self, events, gate):
        self.events, self.gate = events, gate

    async def stream(self, execution_id):
        for i, event in enumerate(self.events):
            if i == 2:
                await self.gate.wait()  # let the job stream deliver first
            yield event


class FakeJobs:
    def __init__(self, gate):
        self.gate = gate
        self.streamed = []

    async def stream(self, job_id):
        self.streamed.append(job_id)
        yield StreamUpdateEvent(steps=[{"type": "thinking_live", "index": 1, "content": "hm"}])
        self.gate.set()
        yield StopEvent()


class FakeApi:
    def __init__(self, events):
        gate = asyncio.Event()
        self.flows = FakeFlows(events, gate)
        self.jobs = FakeJobs(gate)


def step(status, job_id="job-1"):
    return StepRunState(
        path="loop[0].search", step_id="search", step_type="agent",
        status=status, job_id=job_id,
    )


def test_store_follows_run_and_running_agent_job():
    run = FlowRunState(execution_id="r1", flow_id="f", session_id="s", top_level_steps=["loop"])
    events = [
        FlowSnapshotEvent(run=run),
        FlowStepEvent(step=step(StepRunStatus.RUNNING)),
        FlowStepEvent(step=step(StepRunStatus.COMPLETED)),
        FlowRunStatusEvent(status=FlowRunStatus.COMPLETED, current_index=1),
        FlowStopEvent(status=FlowRunStatus.COMPLETED),
    ]
    api = FakeApi(events)
    store = FlowRunStore(api)
    notified = []
    store.subscribe(notified.append)

    async def scenario():
        await store.attach("r1")
        await asyncio.wait_for(asyncio.gather(*store._flow_tasks.values()), 2)
        await asyncio.sleep(0)

    asyncio.run(scenario())
    view = store.get("r1")
    assert view.run.status is FlowRunStatus.COMPLETED
    assert view.run.steps["loop[0].search"].status is StepRunStatus.COMPLETED
    assert api.jobs.streamed == ["job-1"]
    assert view.live_steps["loop[0].search"][0]["content"] == "hm"
    assert not view.streaming
    assert notified and set(notified) == {"r1"}


def test_guess_input_names_skips_steps_loop_and_item_vars():
    cfg = FlowConfig.model_validate({
        "id": "f", "name": "F",
        "steps": [
            {"id": "a", "type": "script", "script": "x",
             "inputs": {"t": "{{ inputs.topic }}", "l": "{{ language | upper }}"}},
            {"id": "l", "type": "loop", "over": "{{ steps.a }}", "item_var": "item",
             "steps": [{"id": "b", "type": "script", "script": "y",
                        "inputs": {"i": "{{ item }}", "n": "{{ loop.index }}"}}]},
        ],
    })
    assert guess_input_names(cfg.steps) == ["topic", "language"]


def test_parse_input_value():
    assert parse_input_value('["a", "b"]') == ["a", "b"]
    assert parse_input_value('{"k": 1}') == {"k": 1}
    assert parse_input_value("plain [text") == "plain [text"
    assert parse_input_value("[not json") == "[not json"
