"""Tool steps: one tool call without a model, through the ToolExecutor (checks,
context, log); the result is the tool's value, structured where the tool
returns data; approval only with 'approve: true'; the consistency check."""

import asyncio

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools import get_all_tools_map, ollama_tool
from visual_agent_forge.backend.forge.tools.library.memory_tool import memory_retrieve_fact
from visual_agent_forge.backend.forge.tools.tool_executor import ToolResult
from visual_agent_forge.backend.models import ToolCallLog
from visual_agent_forge.backend.services import session_history
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.step_handlers import tool_handler
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig

SENT: list[str] = []


@ollama_tool(requires_approval=True)
def send_note(text: str) -> dict:
    """Sends a note (test tool that needs approval)."""
    SENT.append(text)
    return {"sent": True, "chars": len(text)}


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    project.ensure_directories()
    SENT.clear()
    tools = {**get_all_tools_map(), "send_note": send_note}
    monkeypatch.setattr(tool_handler, "get_all_tools_map", lambda: tools)
    return project


def run(project, *steps, inputs=None):
    flow = FlowConfig.model_validate({"id": "report", "name": "Report", "steps": list(steps)})
    state = FlowRunState(execution_id="run-1", flow_id=flow.id, session_id="flow-report-1", inputs=inputs or {})
    asyncio.run(FlowExecutorService().execute(state, flow, project))
    return state


def test_a_tool_step_passes_its_value_on(project):
    state = run(
        project,
        {"id": "total", "type": "tool", "tool": "calculator", "inputs": {"expression": "{{ inputs.a }} * 3"}},
        {"id": "remember", "type": "tool", "tool": "memory_store_fact",
         "inputs": {"key": "last_total", "value": "{{ steps.total }}", "is_private": True}},
        inputs={"a": 14},
    )
    assert state.status is FlowRunStatus.COMPLETED, state.error
    assert "42" in str(state.results["total"])
    # Context injected: the flow's session, the flow as the agent (its private facts)
    with get_session_by_path(project.db_path) as db:
        rows = db.query(ToolCallLog).order_by(ToolCallLog.id).all()
        assert [(r.tool, r.session_id, r.agent_id, r.flow_exec_id) for r in rows] == [
            ("calculator", "flow-report-1", "flow:report", "run-1"),
            ("memory_store_fact", "flow-report-1", "flow:report", "run-1"),
        ]
        turns = session_history.load_turns(db, "flow-report-1")
        assert [t.script for t in turns] == [True, True] and "42" in turns[0].answer
    from visual_agent_forge.backend.forge.tools import ToolExecutor
    def read(session):
        return ToolExecutor([memory_retrieve_fact], context={"_project": project, "_session_id": session,
                                                             "_agent_id": "flow:report"}).execute(
            "memory_retrieve_fact", {"key": "last_total"})
    assert "42" in read("flow-report-1")  # private: the run's session only
    assert "Nothing stored" in read("flow-report-2")


def test_structured_results_are_data():
    assert ToolResult.from_tool_output({"a": [1, 2]}).data == {"a": [1, 2]}
    assert ToolResult.from_tool_output({"a": [1, 2]}) == '{"a": [1, 2]}'  # what the model sees
    assert ToolResult.from_tool_output('{"total_chunks": 3}').data == {"total_chunks": 3}
    assert ToolResult.from_tool_output("Plain text").data == "Plain text"
    assert ToolResult.from_tool_output("[not json").data == "[not json"


def test_a_structured_result_feeds_later_steps(project):
    state = run(
        project,
        {"id": "note", "type": "tool", "tool": "send_note", "approve": True, "inputs": {"text": "Hello"}},
        {"id": "check", "type": "condition", "condition": "steps.note.chars == 5",
         "then": [{"id": "ok", "type": "tool", "tool": "calculator", "inputs": {"expression": "1 + 1"}}]},
    )
    assert state.status is FlowRunStatus.COMPLETED, state.error
    assert state.results["note"] == {"sent": True, "chars": 5} and SENT == ["Hello"]
    with get_session_by_path(project.db_path) as db:
        assert db.query(ToolCallLog).filter(ToolCallLog.tool == "send_note").one().approval == "approved_by_flow"


def test_approval_needs_approve_true(project):
    state = run(project, {"id": "note", "type": "tool", "tool": "send_note", "inputs": {"text": "Hello"}})
    assert state.status is FlowRunStatus.FAILED and SENT == []
    assert "set 'approve: true' on step 'note'" in state.error


def test_tool_errors_fail_the_step(project):
    state = run(project, {"id": "bad", "type": "tool", "tool": "calculator", "inputs": {"expression": "1 / 0"}})
    assert state.status is FlowRunStatus.FAILED and "division" in state.error.lower()
    state = run(project, {"id": "typo", "type": "tool", "tool": "calculator", "inputs": {"expresion": "1"}})
    assert state.status is FlowRunStatus.FAILED and "expression" in state.error


def test_the_check_knows_the_tools(project):
    flow = FlowConfig.model_validate({"id": "f", "name": "F", "steps": [
        {"id": "a", "type": "tool", "tool": "calculater", "inputs": {}},
        {"id": "b", "type": "tool", "tool": "calculator", "inputs": {"expresion": "1"}},
        {"id": "c", "type": "tool", "tool": "smtp_send_email", "inputs": {"to": "a@b.c", "subject": "s", "body": "b"}},
        {"id": "d", "type": "tool", "tool": "generic_api_request", "inputs": {"url": "https://x.y", "method": "{{ inputs.m }}"}},
        # The rule reads only arguments written into the flow: the answer is exact
        {"id": "e", "type": "tool", "tool": "generic_api_request", "inputs": {"url": "https://x.y"}},
        {"id": "f", "type": "tool", "tool": "generic_api_request", "inputs": {"url": "https://x.y", "method": "POST"}},
        {"id": "g", "type": "tool", "tool": "imap_set_flags",
         "inputs": {"email_ids": ["{{ inputs.id }}"], "flag": "\\Answered"}},
        {"id": "h", "type": "tool", "tool": "imap_set_flags",
         "inputs": {"email_ids": ["{{ inputs.id }}"], "flag": "\\Deleted"}},
    ]})
    problems = {(p.step_id, p.severity, p.message.split(":")[0]) for p in check_flow(flow, project)}
    assert ("a", "error", "There is no tool 'calculater'. Did you mean 'calculator'? The tools are in docs/reference/tools.md.") in problems
    assert ("b", "error", "Tool 'calculator' requires argument 'expression', but it is not mapped.") in problems
    assert ("b", "error", "Tool 'calculator' has no argument 'expresion' (arguments") in problems
    assert ("c", "error", "Tool 'smtp_send_email' needs a person's approval") in problems
    assert ("d", "warning", "Tool 'generic_api_request' needs a person's approval (every method except GET)") in problems
    assert not {p for p in problems if p[0] in ("e", "g")}
    assert ("f", "error", "Tool 'generic_api_request' needs a person's approval") in problems
    assert ("h", "error", "Tool 'imap_set_flags' needs a person's approval") in problems
    with pytest.raises(ValueError, match="requires 'tool'"):
        FlowConfig.model_validate({"id": "f", "name": "F", "steps": [{"id": "x", "type": "tool"}]})


def test_tools_for_a_model_only_are_not_for_flows(project):
    flow = FlowConfig.model_validate({"id": "f", "name": "F", "steps": [
        {"id": "a", "type": "tool", "tool": "load_skill_profile", "inputs": {"skill_name": "x"}},
        {"id": "b", "type": "tool", "tool": "session_history_search", "inputs": {"query": "x"}},
    ]})
    problems = {(p.step_id, p.severity, p.message.split(":")[0]) for p in check_flow(flow, project)}
    assert problems == {("a", "error", "Tool 'load_skill_profile' is not for flows"),
                        ("b", "warning", "Tool 'session_history_search'")}
    # Written by hand past the check: the step refuses it
    state = run(project, {"id": "sub", "type": "tool", "tool": "run_sub_agent",
                          "inputs": {"prompt": "p"}})
    assert state.status is FlowRunStatus.FAILED and "'run_sub_agent' is not for flows: Use an agent step" in state.error
