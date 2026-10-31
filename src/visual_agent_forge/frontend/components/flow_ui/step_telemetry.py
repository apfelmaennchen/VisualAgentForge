"""
Visual Agent Forge - Step telemetry
===================================
An agent step's telemetry as text: one short part for the card's header
(how full the context got) and a few lines for its details (tokens, model
calls, where the time went). A flow exists to give a local model one piece
of work at a time; these lines show whether that worked: a step near its
num_ctx does too much at once.

Pure, so the card and the builder panel only draw it.
"""

from __future__ import annotations

from visual_agent_forge.schemas.flow_runs import StepTelemetry

# From here on the context counts as nearly full (the chat's bar turns red there)
FULL = 0.85


def short(telemetry: StepTelemetry | None) -> str:
    """'ctx 18 % of 32,768' (or '5,912 tokens' without num_ctx), with a
    warning when it was nearly full or an answer was cut off."""
    if telemetry is None or not telemetry.model_calls:
        return ""
    share = telemetry.context_share
    text = (f"ctx {share * 100:.0f} % of {telemetry.num_ctx:,}" if share is not None
            else f"ctx {telemetry.context_tokens:,} tokens")
    if share is not None and share >= FULL:
        text = "⚠ " + text
    if telemetry.cut_off:
        text += " · ⚠ cut off"
    return text


def lines(telemetry: StepTelemetry | None) -> list[str]:
    if telemetry is None or not telemetry.model_calls:
        return []
    share = telemetry.context_share
    context = (f"{telemetry.context_tokens:,} of {telemetry.num_ctx:,} tokens ({share * 100:.0f} %)"
               if share is not None else
               f"{telemetry.context_tokens:,} tokens (no num_ctx in the agent: Ollama's default applies)")
    result = [
        f"Context at its fullest: {context}",
        f"{telemetry.model_calls} model call(s): {telemetry.tokens_in:,} tokens in, {telemetry.tokens_out:,} out",
        "Time: " + ", ".join(part for part in (
            f"model {telemetry.model_seconds:.1f} s",
            f"tools {telemetry.tool_seconds:.1f} s" if telemetry.tool_seconds else "",
            f"of which loading the model {telemetry.load_seconds:.1f} s" if telemetry.load_seconds >= 0.5 else "",
        ) if part),
    ]
    if share is not None and share >= FULL:
        result.append("Nearly full: the step does a lot at once. Split it, give it less data "
                      "(a script before it) or fewer tools, or raise num_ctx.")
    if telemetry.cut_off:
        result.append("An answer stopped at its length limit (num_predict or the context).")
    return result
