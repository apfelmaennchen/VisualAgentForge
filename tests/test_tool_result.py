"""Tests for the structured tool error flag (ToolResult / StreamSequencer)."""

import copy

import pytest

from visual_agent_forge.backend.forge.ollama_agent.phase_telemetry import (
    PhaseTelemetry,
    PhaseType,
    StreamEvent,
)
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import (
    StreamSequencer,
)
from visual_agent_forge.backend.forge.tools import ToolExecutor, ToolResult, ollama_tool


@ollama_tool()
def echo(text: str) -> str:
    """Returns the text unchanged."""
    return text


@ollama_tool()
def explode(text: str) -> str:
    """Always raises."""
    raise RuntimeError("kaputt")


@pytest.fixture
def executor():
    return ToolExecutor(tools=[echo, explode])


def test_tool_result_behaves_like_str():
    result = ToolResult("hello", is_error=True)
    assert result == "hello"
    assert str(result) == "hello"
    assert copy.deepcopy(result).is_error is True


@pytest.mark.parametrize(
    "output, expected",
    [
        ("Error: File not found.", True),
        ("Security Error: Access denied.", True),
        ("HTTP Error 404: Not Found", True),
        ("Unexpected error during API request: timeout", True),
        ("Error selecting folder 'INBOX'", True),
        ("All good, 3 rows updated.", False),
        ("Page text mentions a NullPointerException somewhere", False),
        ("The word error appears later in this sentence", False),
    ],
)
def test_soft_error_convention(output, expected):
    assert ToolResult.from_tool_output(output).is_error is expected


def test_executor_success(executor):
    result = executor.execute("echo", {"text": "hi"})
    assert result == "hi"
    assert result.is_error is False


@pytest.mark.parametrize(
    "tool, args",
    [
        ("explode", {"text": "x"}),  # raised exception
        ("echo", {}),  # validation error (missing arg)
        ("echo", "{not json"),  # malformed JSON args
        ("does_not_exist", {}),  # unknown tool
    ],
)
def test_executor_infrastructure_errors_are_flagged(executor, tool, args):
    result = executor.execute(tool, args)
    assert isinstance(result, ToolResult)
    assert result.is_error is True


def _tool_event(result):
    return StreamEvent(
        phase_type=PhaseType.TOOL_EXECUTION,
        tool_call={"name": "echo", "args": {}, "result": result},
        phase_completed=PhaseTelemetry(
            phase_type=PhaseType.TOOL_EXECUTION, name="Execute: echo", wall_duration=0.1
        ),
    )


@pytest.mark.parametrize(
    "result, expected",
    [
        (ToolResult("Execution error in tool 'x': boom", is_error=True), True),
        (ToolResult("Error: looks bad but tool says ok", is_error=False), False),
        ("Error: plain string fallback", True),
        ("plain success", False),
    ],
)
def test_sequencer_uses_structured_flag(result, expected):
    steps = StreamSequencer().consume(_tool_event(result))
    assert steps[-1]["type"] == "tool"
    assert steps[-1]["is_error"] is expected
    assert type(steps[-1]["result"]) is str


@ollama_tool()
def typed(count: int, flag: bool = False) -> str:
    """Returns the types it received."""
    return f"{type(count).__name__}:{count} {type(flag).__name__}:{flag}"


def test_arguments_are_converted_and_unknown_ones_named():
    executor = ToolExecutor(tools=[typed])
    assert executor.execute("typed", {"count": "5", "flag": "false"}) == "int:5 bool:False"
    unknown = executor.execute("typed", {"count": 1, "colour": "red"})
    assert unknown.is_error and "Unknown argument(s) colour" in unknown and "Valid: count, flag" in unknown
    invalid = executor.execute("typed", {"count": "many"})
    assert invalid.is_error and "Invalid arguments for tool 'typed': count:" in invalid


@ollama_tool()
def secret_scope(query: str, _allowed_skills: list | None = None) -> str:
    """Reports the injected scope."""
    return f"{query}:{_allowed_skills}"


def test_llm_cannot_set_context_parameters():
    executor = ToolExecutor(tools=[secret_scope])
    assert executor.execute("secret_scope", {"query": "q", "_allowed_skills": ["*"]}) == "q:None"
    scoped = ToolExecutor(tools=[secret_scope], context={"_allowed_skills": ["a"]})
    assert scoped.execute("secret_scope", {"query": "q", "_allowed_skills": ["*"]}) == "q:['a']"


def _reasoning_done():
    return StreamEvent(phase_type=PhaseType.AGENT_REASONING,
                       phase_completed=PhaseTelemetry(phase_type=PhaseType.AGENT_REASONING, name="r"))


def test_text_of_a_later_model_call_starts_a_new_paragraph():
    """What the model writes between tool rounds was glued together into
    one answer: "…spots on body and neckThe analyzer says …"."""
    seq = StreamSequencer()
    for event in (StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta="Plan: a "),
                  StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta="neck"),
                  _reasoning_done(), _tool_event("ok"),
                  StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta="The analyzer says"),
                  _reasoning_done()):
        seq.consume(event)
    assert seq.finalize()[-1]["content"] == "Plan: a neck\n\nThe analyzer says"
