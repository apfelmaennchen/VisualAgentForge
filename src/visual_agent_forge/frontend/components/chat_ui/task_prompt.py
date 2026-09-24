"""
Visual Agent Forge - Task as prompt
===================================
The chat's 📋 button: choose a task, fill in its inputs (the flow start
form's widgets) and get the task's prompt, rendered by the backend exactly
like in a flow step. The chat puts it into the input field to be read,
extended and sent like any message.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui.step_card import FormFields
from visual_agent_forge.schemas.tasks import TaskSummary

# Inputs with these words in their name get a multi-line field
_LONG = ("text", "body", "notes", "content", "description", "instructions", "prompt", "draft", "email")


def input_fields(task: TaskSummary) -> list[dict[str, Any]]:
    """Form fields for the task's inputs: names only, so text; long ones
    (by name) multi-line; all required, like in the template."""
    return [
        {"name": name, "type": "textarea" if any(w in name.lower() for w in _LONG) else "text", "required": True}
        for name in task.input_variables
    ]


def missing_inputs(task: TaskSummary, values: dict[str, Any]) -> list[str]:
    return [name for name in task.input_variables if not str(values.get(name) or "").strip()]


async def choose_task_prompt(api_client: Any) -> str | None:
    """Shows the dialog; returns the prompt, or None if cancelled."""
    tasks, err = await api_client.tasks.list()
    if err:
        ui.notify(f"⚠️ Tasks error: {err}", color="warning")
        return None
    if not tasks:
        ui.notify("This project has no tasks yet (tasks/*.md).", color="info")
        return None
    by_id = {t.task_id: t for t in tasks}
    state: dict[str, Any] = {"task": None, "form": None}

    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[560px] max-w-full"):
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.icon("assignment", color="primary").classes("text-xl")
            ui.label("Task as prompt").classes("text-sm font-bold flex-1")
        select = ui.select(
            {t.task_id: t.name for t in tasks}, label="Task", with_input=True,
            on_change=lambda e: show(e.value),
        ).props("dense outlined").classes("w-full")
        body = ui.column().classes("w-full gap-2")
        error = ui.label("").classes("text-xs text-rose-600")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            use = ui.button("Use as prompt", icon="input", on_click=lambda: submit()).props("color=primary")
            use.set_enabled(False)

        def show(task_id: str | None) -> None:
            task = by_id.get(task_id or "")
            state["task"] = task
            error.set_text("")
            body.clear()
            use.set_enabled(task is not None)
            if task is None:
                return
            with body:
                if task.description:
                    ui.label(task.description).classes("text-xs text-slate-600")
                if task.output_format != "text":
                    ui.label(f"Answer format: {task.output_format}").classes("text-xs text-slate-500")
                state["form"] = FormFields(input_fields(task))
                if not task.input_variables:
                    ui.label("This task has no inputs.").classes("text-xs text-slate-500")

        async def submit() -> None:
            task: TaskSummary | None = state["task"]
            if task is None:
                return
            values = state["form"].values() if state["form"] else {}
            missing = missing_inputs(task, values)
            if missing:
                error.set_text(f"Please fill in: {', '.join(missing)}")
                return
            prompt, err = await api_client.tasks.prompt(task.task_id, {k: str(v) for k, v in values.items()})
            if err:
                error.set_text(err)
                return
            dialog.submit(prompt)

    result = await dialog
    dialog.delete()
    return result
