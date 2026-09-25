"""Tests for the shared SSE wire contract (visual_agent_forge.schemas)."""

import ast
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import visual_agent_forge.schemas as schemas_pkg
from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    JobStreamEventAdapter,
    StepThinkingLive,
    StepTool,
    StopEvent,
    StreamUpdateEvent,
    TurnTelemetrySummary,
)


def _roundtrip(event):
    return JobStreamEventAdapter.validate_json(event.model_dump_json())


def test_stream_update_roundtrip_keeps_step_types():
    event = StreamUpdateEvent(
        steps=[
            StepThinkingLive(index=0, content="hmm"),
            StepTool(name="web_search", args={"q": "x"}, result="ok", duration=0.3),
        ]
    )
    parsed = _roundtrip(event)
    assert isinstance(parsed, StreamUpdateEvent)
    assert isinstance(parsed.steps[0], StepThinkingLive)
    assert isinstance(parsed.steps[1], StepTool)
    assert parsed == event


def test_stop_event_with_structured_payload():
    event = StopEvent(
        telemetry=TurnTelemetrySummary(project="demo", payload={"a": [1, 2]})
    )
    parsed = _roundtrip(event)
    assert isinstance(parsed, StopEvent)
    assert parsed.telemetry.payload == {"a": [1, 2]}
    assert parsed.reason is None


def test_cancelled_stop_and_error_events():
    assert _roundtrip(StopEvent(reason="cancelled")).reason == "cancelled"
    parsed = _roundtrip(ErrorEvent(message="boom"))
    assert isinstance(parsed, ErrorEvent)
    assert parsed.message == "boom"


def test_legacy_dict_format_still_validates():
    raw = {
        "type": "stream_update",
        "steps": [
            {"type": "thinking", "index": 0, "content": "done"},
            {"type": "content_live", "content": "Hel"},
        ],
    }
    parsed = JobStreamEventAdapter.validate_json(json.dumps(raw))
    assert isinstance(parsed, StreamUpdateEvent)
    assert [s.type for s in parsed.steps] == ["thinking", "content_live"]


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "token", "content": "x"},
        {"type": "stream_update", "steps": [{"type": "thought", "content": "x"}]},
    ],
)
def test_unknown_types_raise_instead_of_vanishing(raw):
    with pytest.raises(ValidationError):
        JobStreamEventAdapter.validate_json(json.dumps(raw))


def test_schemas_package_does_not_import_backend_or_frontend():
    forbidden = ("visual_agent_forge.backend", "visual_agent_forge.frontend")
    pkg_dir = Path(schemas_pkg.__file__).parent
    for py_file in pkg_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                assert not name.startswith(forbidden), f"{py_file.name} imports {name}"
