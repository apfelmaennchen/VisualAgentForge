"""Turn limits of the ReAct loop: max_tool_turns counts tool rounds, the
user sees when the limit was reached, a blank answer is replaced, and a
call repeated right after itself is not run again."""

from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import (
    BUDGET_ANNOUNCEMENT,
    ReActOrchestrator,
)
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import StreamSequencer
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.config import settings

RUNS: list[str] = []


@ollama_tool()
def lookup(city: str) -> str:
    """Looks up a city (test tool)."""
    RUNS.append(city)
    return f"{city}: 12 degrees"


def call(city):
    return {"function": {"name": "lookup", "arguments": {"city": city}}}


class ScriptedClient:
    """Answers each chat() with the next scripted reply: a list of tool
    calls or a text. Records whether tools were offered."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        reply = self.replies.pop(0) if self.replies else "done"
        message = {"tool_calls": reply} if isinstance(reply, list) else {"content": reply}
        return iter([{"message": message, "done": True}])


def run(max_tool_turns, replies):
    RUNS.clear()
    orchestrator = ReActOrchestrator(model="m", max_tool_turns=max_tool_turns,
                                     tool_executor=ToolExecutor([lookup], context={}))
    orchestrator.client = ScriptedClient(replies)
    sequencer = StreamSequencer()
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "Weather?"}])
    try:
        while True:
            sequencer.consume(next(stream))
    except StopIteration as stop:
        history, _ = stop.value
    return orchestrator.client, sequencer.finalize(), history


def test_max_tool_turns_counts_tool_rounds():
    client, steps, _ = run(2, [[call("Berlin")], [call("Paris")], "Berlin 12, Paris 12."])
    assert RUNS == ["Berlin", "Paris"]  # two rounds with tools (it used to be one)
    assert [bool(c["tools"]) for c in client.calls] == [True, True, True]
    assert not any(s["type"] == "notice" for s in steps)
    assert steps[-1] == {"type": "content", "content": "Berlin 12, Paris 12."}


def test_the_limit_is_shown_and_the_model_answers_without_tools():
    client, steps, history = run(2, [[call("A")], [call("B")], [call("C")], "Answer from A and B."])
    assert RUNS == ["A", "B"]  # C asked after the budget: not run
    assert client.calls[-1]["tools"] is None
    assert client.calls[-1]["messages"][-1] == {"role": "user", "content": BUDGET_ANNOUNCEMENT}
    # No thinking in that step: thinking models planned the next tool call there
    assert client.calls[-1]["think"] is False and "think" not in client.calls[0]
    assert "Do not plan or announce further tool calls" in BUDGET_ANNOUNCEMENT
    notice = next(s for s in steps if s["type"] == "notice")
    assert notice["status"] == "limit" and "2 tool rounds" in notice["content"]
    assert steps[-1]["content"] == "Answer from A and B."
    # The announcement is not kept in the history of the session
    assert all(m.get("content") != BUDGET_ANNOUNCEMENT for m in history)


def test_a_blank_answer_after_the_limit_is_replaced():
    _, steps, history = run(1, [[call("A")], [call("B")], ""])
    assert steps[-1]["type"] == "content" and "tool limit was reached after 1 tool rounds" in steps[-1]["content"]
    assert history[-1]["content"] == steps[-1]["content"]


def test_a_repeated_call_is_not_run_again_and_a_stuck_model_is_stopped():
    _, steps, _ = run(10, [[call("A")], [call("A")], [call("A")], "Only A."])
    assert RUNS == ["A"]  # the two repeats were not executed
    tools = [s for s in steps if s["type"] == "tool"]
    assert [t["is_error"] for t in tools] == [False, True, True]
    assert "Not run again" in tools[1]["result"]
    notice = next(s for s in steps if s["type"] == "notice")
    assert "repeated the same tool call" in notice["content"]
    assert steps[-1]["content"] == "Only A."


def test_a_call_repeated_after_another_one_runs():
    run(10, [[call("A")], [call("B")], [call("A")], "ok"])
    assert RUNS == ["A", "B", "A"]


def test_zero_turns_means_no_tools_and_agents_default_to_the_setting():
    client, _, _ = run(0, ["Just an answer."])
    assert client.calls[0]["tools"] is None and RUNS == []
    assert AgentConfig(name="a", system_prompt="x").max_tool_turns == settings.DEFAULT_MAX_TOOL_TURNS


def test_the_notice_step_passes_the_stream_contract():
    # The job worker sends the steps as a StreamUpdateEvent: a step type
    # missing from the schema used to stop the whole job
    from visual_agent_forge.schemas.job_stream_event import StreamUpdateEvent

    _, steps, _ = run(1, [[call("A")], [call("B")], "ok"])
    event = StreamUpdateEvent(steps=steps)
    assert any(step.type == "notice" and step.status == "limit" for step in event.steps)


class FullContextClient:
    """A call that ends at num_ctx: Ollama's done_reason 'length'."""

    def __init__(self, text):
        self.text = text

    def chat(self, **kwargs):
        return iter([{"message": {"content": self.text, "thinking": "a long plan"}, "done": True,
                      "done_reason": "length", "prompt_eval_count": 30000, "eval_count": 2768}])


def run_full(text):
    orchestrator = ReActOrchestrator(model="m", max_tool_turns=3, options={"num_ctx": 32768},
                                     tool_executor=ToolExecutor([lookup], context={}))
    orchestrator.client = FullContextClient(text)
    sequencer = StreamSequencer()
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "Rewrite the guide"}])
    try:
        while True:
            sequencer.consume(next(stream))
    except StopIteration:
        pass
    return sequencer.finalize()


def test_a_full_context_is_said_instead_of_a_blank_answer():
    """The chat showed the telemetry and no answer when the context ran
    full (qwen4 rewriting a 21,500-character guide in a long session)."""
    steps = run_full("")
    assert steps[-1]["type"] == "content"
    assert steps[-1]["content"].startswith("(No answer: the context was full (num_ctx 32,768 tokens)")
    cut = run_full("The guide begins with")
    notice = next(s for s in cut if s["type"] == "notice")
    assert "may be cut off" in notice["content"] and cut[-1]["content"] == "The guide begins with"


def test_tool_results_are_sent_with_tool_name():
    """Ollama takes the tool's name from "tool_name", not "name" (dropped)."""
    client, _, _ = run(2, [[call("Berlin")], "Berlin 12."])
    result = client.calls[1]["messages"][-1]
    assert result == {"role": "tool", "content": "Berlin: 12 degrees", "tool_name": "lookup"}


class LostTextClient:
    """Ollama's qwen4 parser dropped the rest of a dossier after the
    <tool_call> token: 5,056 tokens written, about 1,800 arrived."""

    def __init__(self, text, eval_count):
        self.text, self.eval_count = text, eval_count

    def chat(self, **kwargs):
        return iter([{"message": {"content": self.text}, "done": True, "done_reason": "stop",
                      "prompt_eval_count": 14000, "eval_count": self.eval_count}])


def run_lost(text, eval_count):
    orchestrator = ReActOrchestrator(model="qwen4:latest", max_tool_turns=0, tool_executor=ToolExecutor([], context={}))
    orchestrator.client = LostTextClient(text, eval_count)
    sequencer = StreamSequencer()
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "Write the dossier"}])
    try:
        while True:
            sequencer.consume(next(stream))
    except StopIteration:
        pass
    return sequencer.finalize()


def test_text_the_model_wrote_and_that_never_arrived_is_said():
    cut = "## Formats\n\n- **Qwen:** the model responds with a `" + "x " * 3500
    steps = run_lost(cut, 5056)
    notice = next(s for s in steps if s["type"] == "notice")
    assert "wrote 5,056 tokens, but only about" in notice["content"] and "may be cut off" in notice["content"]
    assert steps[-1]["content"] == cut  # the text itself is passed on as it came
    whole = run_lost("word " * 1000, 1100)  # about 1,250 tokens by the estimate: all there
    assert not any(s["type"] == "notice" for s in whole)


def test_the_estimate_of_tokens():
    from visual_agent_forge.backend.forge.ollama_agent import lost_output

    assert lost_output.estimated_tokens("abcd" * 10) == 10
    assert lost_output.estimated_tokens("工具调用") == 4  # a wide character is about one token
    assert lost_output.estimated_tokens("abcd 1234") == 5.25  # a digit is one token
    assert lost_output.notice(150, "") is None  # too short to judge
    assert lost_output.notice(400, "", thinking="t" * 1000) is None  # thinking counts as arrived
    assert lost_output.notice(400, "", tool_calls=[{"function": {"name": "n", "arguments": {"a": "b" * 900}}}]) is None
    assert lost_output.notice(400, "short") is not None


def test_a_tool_call_full_of_numbers_is_not_taken_for_lost_text():
    """qwen4 computed a pie chart's arcs with the calculator: 516 tokens,
    all arrived, but by 4 characters a token only 239 (2026-12-29)."""
    from visual_agent_forge.backend.forge.ollama_agent import lost_output

    thinking = ("Need proper syntax. Let me compute values individually. Mid-angle for A: 26% -> 93.6 degrees. "
                "sin(93.6)=0.99803, cos(93.6)= -0.06279. So label x = cx + 110*sin(93.6)= 250+109.78, y = cy - "
                "110*cos = 250 + 6.9. I mixed up. Let me redo carefully with calculator expressions properly. "
                "Let me compute: s187 = sin(187.2 degrees)... calculator sin takes radians. Use sin(187.2*pi/180). "
                "For theta=93.6: sin=0.998, cos=-0.0628 -> x=250+109.8=359.8, y=250+6.9=256.9.")
    expression = ("[round(250 + 170*sin(187.2*pi/180), 2), round(250 - 170*cos(187.2*pi/180), 2), "
                  "round(250 + 170*sin(252*pi/180), 2), round(250 - 170*cos(252*pi/180), 2), "
                  "round(250 + 110*sin(93.6*pi/180), 2), round(250 - 110*cos(93.6*pi/180), 2), "
                  "round(250 + 110*sin(219.6*pi/180), 2), round(250 - 110*cos(219.6*pi/180), 2), "
                  "round(250 + 110*sin(306*pi/180), 2), round(250 - 110*cos(306*pi/180), 2)]")
    calls = [{"function": {"name": "calculator", "arguments": {"expression": expression}}}]
    assert lost_output.notice(516, "", thinking, calls) is None
