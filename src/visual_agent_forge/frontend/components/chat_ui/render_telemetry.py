from typing import Optional, Dict, Any
from nicegui import ui

from visual_agent_forge.frontend.components.model_request_dialog import show_model_request


def context_tokens(phases: list) -> int:
    """How full the context got: the fullest single model call (its prompt
    and answer). Every tool round is a new call that sends the whole
    conversation again, so a sum over the calls counts the same prompt
    once per round: "what is today's date?" (two calls) showed 29 % where
    the context held 15 %, a question with four calls 82 % for about 30 %."""
    return max(
        ((_get_val(p, "prompt_tokens", 0) or 0) + (_get_val(p, "eval_tokens", 0) or 0) for p in phases),
        default=0,
    )


def render_extended_telemetry(turn_telemetry: Optional[Dict[str, Any]], api_client: Any = None) -> None:
    if not turn_telemetry:
        return

    phases = _get_val(turn_telemetry, "phases", []) or []

    ctx_used = context_tokens(phases)
    model_calls = sum(1 for p in phases if (_get_val(p, "prompt_tokens", 0) or 0) > 0)

    # 0 or missing: the agent sets no num_ctx, Ollama's default applies (unknown here)
    ctx_limit = _get_val(turn_telemetry, "num_ctx") or _get_val(turn_telemetry, "context_limit") or 0

    ctx_pct = (ctx_used / ctx_limit) if ctx_limit else 0.0
    ctx_pct_display = ctx_pct * 100

    # Aggregate timing metrics
    cold_load = sum(
        _get_val(p, "gpu_load_sec", _get_val(p, "load_duration_sec", 0.0)) or 0.0
        for p in phases
    )
    gpu_prefill = sum(
        _get_val(p, "gpu_prefill_sec", _get_val(p, "prompt_eval_duration_sec", 0.0)) or 0.0
        for p in phases
    )
    gpu_eval = sum(
        _get_val(p, "gpu_eval_sec", _get_val(p, "eval_duration_sec", 0.0)) or 0.0
        for p in phases
    )

    tool_exec = 0.0
    model_wall = 0.0
    for p in phases:
        p_type_str = str(_get_val(p, "phase_type", "")).lower()
        if "tool_execution" in p_type_str:
            tool_exec += _get_val(p, "wall_duration", 0.0) or 0.0
        else:
            model_wall += _get_val(p, "wall_duration", 0.0) or 0.0

    total_wall = _get_val(turn_telemetry, "total_wall_time", None)
    if total_wall is None:
        total_wall = sum(_get_val(p, "wall_duration", 0.0) or 0.0 for p in phases)

    total_pure_gpu = gpu_prefill + gpu_eval
    system_overhead = max(0.0, total_wall - (cold_load + total_pure_gpu + tool_exec))

    # Token counts
    total_prompt_tokens = sum(
        _get_val(p, "prompt_tokens", _get_val(p, "prompt_eval_count", 0)) or 0 for p in phases
    )
    total_gen_tokens = sum(
        _get_val(p, "eval_tokens", _get_val(p, "gen_tokens", 0)) or 0 for p in phases
    )

    # Cloud models report token counts but no load/prefill/eval durations.
    # Then only the wall-clock time of the model calls is known.
    no_model_timings = (
        cold_load == 0 and total_pure_gpu == 0 and (total_prompt_tokens or total_gen_tokens) > 0
    )
    if no_model_timings:
        system_overhead = max(0.0, total_wall - (model_wall + tool_exec))

    # Rates
    avg_prefill_tps = (total_prompt_tokens / gpu_prefill) if gpu_prefill > 0 else 0.0
    avg_gen_tps = (total_gen_tokens / gpu_eval) if gpu_eval > 0 else 0.0

    bar_color = "primary"
    if ctx_pct > 0.85:
        bar_color = "negative"
    elif ctx_pct > 0.65:
        bar_color = "warning"

    model = _get_val(turn_telemetry, "model")
    options = _get_val(turn_telemetry, "options") or {}
    thinking_history = _get_val(turn_telemetry, "thinking_history")
    with ui.expansion(
        # The model in the header: which one answered stays visible after the agent file changed
        text=f"Telemetry & Performance · {model}" if model else "Telemetry & Performance",
        icon="speed"
    ).props('header-class="w-full text-slate-800 font-semibold"').classes(
        "w-full bg-slate-100 border border-slate-300 rounded-xl my-1"
    ):
        with ui.column().classes("w-full p-3 gap-2 text-sm text-slate-700"):
            if model:
                with ui.row().classes("w-full items-baseline gap-2 text-sm"):
                    ui.label(f"🤖 Model: {model}").classes("font-bold")
                    if options:
                        ui.label(options_text(options)).classes("text-slate-500 text-xs")
                    if thinking_history:
                        ui.label(f"thinking of earlier turns: {thinking_history}").classes(
                            "text-slate-500 text-xs")
                ui.separator()
            with ui.column().classes("w-full gap-1"):
                with ui.row().classes("w-full justify-between items-center text-sm"):
                    ui.label("🧠 Context Window").classes("font-bold")
                    ui.label(
                        f"{ctx_pct_display:.1f}% ({ctx_used:,} / {ctx_limit:,} Tokens)" if ctx_limit
                        else f"{ctx_used:,} Tokens (no num_ctx: Ollama's default)"
                    ).classes("text-slate-500 text-sm")

                ui.linear_progress(value=min(1.0, ctx_pct), show_value=False, color=bar_color).props(
                    "instant-feedback stripe animated"
                ).classes("h-2 rounded w-full")
                if model_calls > 1:
                    ui.label(
                        f"The fullest of {model_calls} model calls: each tool round sends the whole "
                        f"conversation again (prefill below counts them all)."
                    ).classes("text-xs text-slate-500")

            history = _get_val(turn_telemetry, "history") or {}
            job_id = _get_val(turn_telemetry, "job_id")
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                if history.get("turns") or history.get("not_sent"):
                    ui.label(history_text(history)).classes("text-xs text-slate-600")
                ui.space()
                if job_id and api_client is not None:
                    ui.button("What the model got", icon="visibility",
                              on_click=lambda j=job_id: show_model_request(api_client, j)).props(
                        "flat dense no-caps size=sm").tooltip(
                        "The last model call of this answer, word for word (kept in memory for recent answers)")

            ui.separator()

            ui.label("⏱️ Timings").classes("font-bold text-sm")
            with ui.grid(columns=2).classes("w-full gap-x-4 gap-y-1 text-slate-700 text-sm"):
                if no_model_timings:
                    ui.label(f"☁️ Model: {model_wall:.2f}s").classes("text-sm")
                    ui.label(f"🔢 Tokens: {total_prompt_tokens:,} in · {total_gen_tokens:,} out").classes("text-sm")
                else:
                    ui.label(f"🧊 Load: {cold_load:.2f}s").classes("text-sm")
                    ui.label(f"⚡ Prefill: {gpu_prefill:.2f}s ({total_prompt_tokens} Tok @ {avg_prefill_tps:.1f} T/s)").classes("text-sm")
                    ui.label(f"🚀 Gen: {gpu_eval:.2f}s ({total_gen_tokens} Tok @ {avg_gen_tps:.1f} T/s)").classes("text-sm")
                ui.label(f"🛠️ Tools: {tool_exec:.2f}s").classes("text-sm")
                ui.label(f"🐢 Overhead: {system_overhead:.2f}s").classes("text-sm")
                ui.label(f"🎯 Total: {total_wall:.2f}s").classes("font-bold text-slate-900 text-sm")
            if no_model_timings:
                ui.label(
                    "The model reported no load/prefill/generation timings (a cloud model, or a server "
                    "that sends none, e.g. Lemonade); 'Model' is the wall-clock time of its calls."
                ).classes("text-xs text-slate-500")


def history_text(history: Dict[str, Any]) -> str:
    """What of the earlier turns the model got, in one line: shortening
    happens in the background, so the telemetry says it."""
    turns, outlined = history.get("turns", 0), history.get("outlined") or []
    # Which turns were shortened: the parts of "What the model got" beside it say so
    parts = [f"📜 Context: {turns} earlier turn{'s' if turns != 1 else ''} sent"]
    if outlined:
        parts.append(f"{len(outlined)} shortened to outlines")
    else:
        parts.append("all whole" if turns else "")
    if history.get("skills_left_out"):
        parts.append(f"skills of {history['skills_left_out']} older turn(s) left out")
    if history.get("not_sent"):
        parts.append(f"{history['not_sent']} older turn(s) not sent")
    return " · ".join(p for p in parts if p)


def options_text(options: Dict[str, Any]) -> str:
    """The turn's Ollama options in one line: num_ctx 16000 · think false."""
    return " · ".join(f"{key} {str(value).lower() if isinstance(value, bool) else value}"
                      for key, value in options.items())


def _get_val(obj: Any, key: str, default: Any = None) -> Any:
    """Extracts a value safely from a dictionary or an object attribute."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)
