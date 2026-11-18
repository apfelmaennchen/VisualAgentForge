import json
from typing import Any, Dict, Optional, Tuple
from nicegui import ui

from visual_agent_forge.frontend.components.open_links import render_open_links

def _format_json_or_text(val: Any) -> str:
    """Formats raw values into formatted JSON strings or plain text."""
    if val is None:
        return "null"
    if isinstance(val, (dict, list)):
        return json.dumps(val, indent=2, ensure_ascii=False)
    if isinstance(val, str):
        val_trimmed = val.strip()
        if (val_trimmed.startswith("{") and val_trimmed.endswith("}")) or (
            val_trimmed.startswith("[") and val_trimmed.endswith("]")
        ):
            try:
                parsed = json.loads(val_trimmed)
                return json.dumps(parsed, indent=2, ensure_ascii=False)
            except Exception:
                pass
        return val
    return str(val)


def render_message_step(
    step: Dict[str, Any],
    is_active: bool = False
) -> Tuple[Optional[ui.expansion], Optional[ui.markdown]]:
    """
    Renders execution steps (Thinking or Tools) into expansion elements.
    Returns UI element references for streaming updates.
    """
    step_type = str(step.get("type") or step.get("event") or "").lower()

    # 1. THINKING STEP
    # "thinking_live": a thinking block that is still being written
    if step_type in ("thinking", "thought", "thinking_live"):
        content = step.get("content") or step.get("thought") or ""

        exp = ui.expansion(
            text="THINKING...",
            icon="psychology",
            value=is_active
        ).props('header-class="w-full text-slate-800 font-semibold"').classes(
            "w-full min-w-full bg-slate-100 border border-slate-300 rounded-xl my-1"
        )

        with exp:
            with ui.column().classes("w-full p-3 gap-2 text-sm text-slate-700 min-w-0 max-w-full overflow-x-auto"):
                if is_active:
                    with ui.row().classes("items-center gap-2 mb-1 w-full"):
                        ui.spinner(size="xs", color="slate-7")
                        ui.label("Thinking in progress...").classes("text-xs text-slate-500 italic")

                text_md_element = ui.markdown(content).classes(
                    "w-full text-slate-700 text-sm italic leading-relaxed break-words min-w-0 overflow-x-auto [&_pre]:overflow-x-auto [&_pre]:max-w-full"
                )

        return exp, text_md_element

    # 2. TOOL EXECUTION STEP
    elif step_type in ("tool", "tool_call", "tool_execution", "action", "call"):
        tool_name = (
            step.get("tool_name")
            or step.get("tool")
            or step.get("name")
            or step.get("action")
            or "Tool Execution"
        )

        exp = ui.expansion(
            text=f"Tool Execution: {tool_name}",
            icon="build"
        ).props('header-class="w-full text-slate-800 font-semibold"').classes(
            "w-full min-w-full bg-slate-200/80 border border-slate-300 rounded-xl my-1"
        )

        with exp:
            with ui.column().classes("w-full p-3 gap-2 text-sm text-slate-700 min-w-0 max-w-full overflow-x-auto"):
                args = step.get("args") or step.get("input") or step.get("payload") or step.get("tool_input")
                if args:
                    ui.label("Input / Parameters:").classes("font-bold text-xs text-slate-600")
                    formatted_args = _format_json_or_text(args)
                    ui.markdown(
                        f'<pre class="w-full text-xs rounded bg-slate-800 text-slate-100 p-3 overflow-x-auto whitespace-pre font-mono m-0 max-w-full">{formatted_args}</pre>'
                    )

                output = step.get("output") or step.get("result") or step.get("observation")
                if output:
                    ui.label("Result / Output:").classes("font-bold text-xs text-slate-600 mt-1")
                    formatted_output = _format_json_or_text(output)
                    ui.markdown(
                        f'<pre class="w-full text-xs rounded bg-slate-900 text-emerald-400 p-3 overflow-x-auto whitespace-pre font-mono m-0 max-w-full">{formatted_output}</pre>'
                    )
                    if step.get("is_error"):
                        render_open_links(output)

        return exp, None

    # 3. APPROVAL OF A TOOL CALL (history: outcome only, no buttons)
    elif step_type == "approval":
        from visual_agent_forge.frontend.components.approval_card import ApprovalCard

        ApprovalCard(step)
        return None, None

    # 4. END OF A TURN THAT DID NOT FINISH (cancelled, error, interrupted)
    elif step_type == "notice":
        render_notice(step)
        return None, None

    # Ignore content and text steps within step rendering
    return None, None


NOTICE_STYLES = {
    "cancelled": ("block", "text-amber-900 bg-amber-50 border-amber-300"),
    "error": ("error_outline", "text-rose-900 bg-rose-50 border-rose-300"),
    "interrupted": ("power_off", "text-slate-800 bg-slate-100 border-slate-300"),
    "running": ("hourglass_top", "text-sky-900 bg-sky-50 border-sky-200"),
    "queued": ("schedule", "text-slate-800 bg-slate-50 border-slate-300"),
    "limit": ("speed", "text-amber-900 bg-amber-50 border-amber-300"),
    "info": ("info", "text-sky-900 bg-sky-50 border-sky-200"),
}


def render_notice(step: Dict[str, Any]) -> None:
    icon, colors = NOTICE_STYLES.get(str(step.get("status")), NOTICE_STYLES["interrupted"])
    with ui.row().classes(f"w-full items-start gap-2 no-wrap border rounded-lg px-3 py-2 my-1 {colors}"):
        ui.icon(icon).classes("text-lg flex-none")
        ui.label(step.get("content") or "").classes("text-xs whitespace-pre-wrap break-words")