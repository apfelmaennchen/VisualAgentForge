"""Ollama stops an answer it cannot read: an invented tool name
(`calculate` for `calculator`), arguments that are no JSON, a model that
repeats itself. That ended the whole turn (a portfolio analysis with 64
tool calls lost, 2026-12-21); now the model is told and answers again."""

import ollama
import pytest

from visual_agent_forge.backend.forge.ollama_agent import model_output_errors
from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import ReActOrchestrator
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import StreamSequencer
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool


@ollama_tool()
def calculator(expression: str) -> str:
    """Computes an expression (test tool)."""
    return "Result: 4"


def failing(error):
    """A stream that gives a bit of text, then fails as Ollama does."""
    yield {"message": {"content": "Let me "}}
    raise ollama.ResponseError(error, -1)


class Client:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(list(kwargs["messages"]))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            return failing(str(reply))
        message = {"tool_calls": reply} if isinstance(reply, list) else {"content": reply}
        return iter([{"message": message, "done": True}])


def run(replies):
    orchestrator = ReActOrchestrator(model="m", max_tool_turns=4,
                                     tool_executor=ToolExecutor([calculator], context={}))
    orchestrator.client = Client(replies)
    sequencer = StreamSequencer()
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "2+2?"}])
    try:
        while True:
            sequencer.consume(next(stream))
    except StopIteration as stop:
        history, _ = stop.value
    return orchestrator.client, sequencer.finalize(), history


def test_an_invented_tool_name_is_told_and_the_model_answers_again():
    call = [{"function": {"name": "calculator", "arguments": {"expression": "2+2"}}}]
    client, steps, history = run([Exception("tool 'calculate' not found"), call, "It is 4."])
    note = client.calls[1][-1]
    assert note["role"] == "user" and "no tool 'calculate'" in note["content"]
    assert "Did you mean 'calculator'?" in note["content"]
    assert any(s["type"] == "notice" and "answers again (retry 1 of 2)" in s["content"] for s in steps)
    assert steps[-1] == {"type": "content", "content": "It is 4."}
    # The note and the dropped answer are not kept in the session's history
    assert not any("could not be read" in str(m.get("content")) for m in history)


@pytest.mark.parametrize("error, says", [
    ('invalid arguments in call to tool "generic_api_request": invalid character \'U\' looking for '
     "beginning of object key string | repair failed to produce valid JSON arguments", "were no valid JSON"),
    ("prediction aborted, token repeat limit reached", "repeated the same words"),
])
def test_arguments_that_are_no_json_and_a_loop_of_repeats_are_retried(error, says):
    client, steps, _ = run([Exception(error), "It is 4."])
    assert says in client.calls[1][-1]["content"]
    assert steps[-1]["content"] == "It is 4."


def test_after_two_retries_or_for_another_error_the_turn_ends():
    error = "tool 'calculate' not found"
    with pytest.raises(ollama.ResponseError):
        run([Exception(error), Exception(error), Exception(error), "never"])
    with pytest.raises(ollama.ResponseError):
        run([Exception("model requires more system memory"), "never"])
    assert model_output_errors.note_for_model("connection refused", ["calculator"]) is None


def test_the_dropped_text_leaves_the_answer_and_earlier_text_stays():
    """A loop of repeats streamed before Ollama stopped it is not saved."""
    call = [{"function": {"name": "calculator", "arguments": {"expression": "2+2"}}}]
    client, steps, _ = run([call, Exception("prediction aborted, token repeat limit reached"), "It is 4."])
    assert [s["type"] for s in steps] == ["tool", "notice", "content"]
    assert steps[-1]["content"] == "It is 4."
