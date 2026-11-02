"""The chat's context bar: the fullest model call, not the sum of all
calls (each tool round sends the whole conversation again)."""

from visual_agent_forge.frontend.components.chat_ui.render_telemetry import context_tokens


def test_the_context_is_the_fullest_call_not_the_sum():
    # A question with one tool call: the prompt again, with the call and its result
    phases = [{"prompt_tokens": 4_700, "eval_tokens": 60}, {"phase_type": "tool_execution"},
              {"prompt_tokens": 4_800, "eval_tokens": 40}]
    assert context_tokens(phases) == 4_840


def test_no_calls_no_context():
    assert context_tokens([]) == 0
