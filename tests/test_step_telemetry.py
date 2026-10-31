"""An agent step keeps its turn's telemetry in short (the fullest context,
tokens, time), and the flow view shows it: whether a step fits a local
model's context is what a flow is for."""

from visual_agent_forge.backend.forge.ollama_agent.phase_telemetry import (
    AgentTurnTelemetry,
    PhaseTelemetry,
    PhaseType,
)
from visual_agent_forge.backend.services.flows.step_handlers.agent_handler import step_telemetry
from visual_agent_forge.frontend.components.flow_ui import step_telemetry as text
from visual_agent_forge.frontend.components.flow_ui.build_progress import progress
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState, StepRunStatus, StepTelemetry


def _turn(num_ctx=8192, done="stop"):
    return AgentTurnTelemetry(turn_index=0, model="gemma4:26b", context_limit=num_ctx, phases=[
        PhaseTelemetry(phase_type=PhaseType.TOOL_SELECTION, name="a", wall_duration=4.0, gpu_load_sec=2.0,
                       prompt_tokens=3000, eval_tokens=100),
        PhaseTelemetry(phase_type=PhaseType.TOOL_EXECUTION, name="t", wall_duration=1.5),
        PhaseTelemetry(phase_type=PhaseType.FINAL_SYNTHESIS, name="b", wall_duration=6.0,
                       prompt_tokens=7000, eval_tokens=300, done_reason=done),
    ])


def test_the_summary_takes_the_fullest_call_and_splits_the_time():
    summary = step_telemetry(_turn())
    assert summary == StepTelemetry(model="gemma4:26b", num_ctx=8192, context_tokens=7300, tokens_in=10000,
                                    tokens_out=400, model_calls=2, model_seconds=10.0, tool_seconds=1.5,
                                    load_seconds=2.0)
    assert step_telemetry(None) is None


def test_the_short_text_warns_when_nearly_full_or_cut_off():
    assert text.short(step_telemetry(_turn(num_ctx=32768))) == "ctx 22 % of 32,768"
    assert text.short(step_telemetry(_turn())) == "⚠ ctx 89 % of 8,192"
    assert text.short(step_telemetry(_turn(num_ctx=0))) == "ctx 7,300 tokens"
    assert text.short(step_telemetry(_turn(num_ctx=32768, done="length"))).endswith("⚠ cut off")
    assert text.short(None) == "" and text.lines(StepTelemetry()) == []


def test_the_lines_say_what_to_do_when_nearly_full():
    lines = text.lines(step_telemetry(_turn()))
    assert lines[0] == "Context at its fullest: 7,300 of 8,192 tokens (89 %)"
    assert lines[1] == "2 model call(s): 10,000 tokens in, 400 out"
    assert lines[2] == "Time: model 10.0 s, tools 1.5 s, of which loading the model 2.0 s"
    assert lines[3].startswith("Nearly full: the step does a lot at once.")
    assert "Ollama's default" in text.lines(step_telemetry(_turn(num_ctx=0)))[0]


def test_the_builder_progress_shows_the_context():
    state = StepRunState(path="draft", step_id="draft", step_type="agent", status=StepRunStatus.COMPLETED,
                         model="gemma4:26b", telemetry=step_telemetry(_turn(num_ctx=32768)))
    run = FlowRunState(execution_id="x", flow_id="vaf_build_flow", session_id="s", steps={"draft": state})
    assert progress(run)[0].detail == "gemma4:26b · ctx 22 % of 32,768"


def test_a_stored_run_keeps_it():
    state = StepRunState(path="a", step_id="a", step_type="agent", telemetry=step_telemetry(_turn()))
    assert StepRunState.model_validate_json(state.model_dump_json()).telemetry.context_tokens == 7300
