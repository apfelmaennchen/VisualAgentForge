"""
Visual Agent Forge - Flow result
================================
The result of a finished flow run in the inspector column: the flow's output
(`output:` in the flow file, else the last step with a result), rendered as
Markdown, a table or JSON, with copy, download and "open the session in the
Workbench" and the run record (what happened, as Markdown), and for a flow
or task file in a text output the buttons to its editor; below it the
results of all steps. A failed run shows its error and the step to retry.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import take_over_buttons
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.file_preview import find_documents, render_thumbnails
from visual_agent_forge.frontend.components.flow_ui.readable import readable
from visual_agent_forge.frontend.components.flow_ui.step_card import render_value
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus

MAX_TABLE_ROWS = 200


def run_output(run: FlowRunState) -> tuple[Any, str | None]:
    """(output, where from). Runs finished before flows had an output field
    fall back to the default rule."""
    if run.output_from is not None or run.output is not None:
        return run.output, run.output_from
    step_id = run.default_output_step()
    return (run.results.get(step_id), step_id) if step_id else (None, None)


def table_rows(value: Any) -> list[dict[str, Any]] | None:
    """A list of flat records (e.g. from a structured output) as table rows."""
    if not isinstance(value, list) or not value or not all(isinstance(v, dict) for v in value):
        return None
    if any(isinstance(cell, (dict, list)) for row in value for cell in row.values()):
        return None
    return value[:MAX_TABLE_ROWS]


def as_text(value: Any) -> tuple[str, str]:
    """(file content, extension) for copy and download."""
    if isinstance(value, str):
        return value, "md"
    return json.dumps(value, indent=2, ensure_ascii=False, default=str), "json"


def duration_text(run: FlowRunState) -> str:
    seconds = max(0, int((run.updated_at - run.created_at).total_seconds()))
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def failed_step(run: FlowRunState) -> str | None:
    return next((path for path, s in run.steps.items() if s.status.value == "failed" and "." not in path
                 and "[" not in path), None)


def show_record(markdown: str, path: str) -> None:
    """The run record in a dialog, with download; the file is in the run's work folder."""
    name = path.rsplit("/", 1)[-1] or "run_record.md"
    with ui.dialog() as dialog, ui.card().classes("w-[900px] max-w-[95vw] h-[85vh] p-0 gap-0"):
        with ui.row().classes("w-full items-center justify-between px-4 py-2 border-b border-slate-200"):
            with ui.column().classes("gap-0"):
                ui.label("Run record").classes("text-sm font-bold")
                ui.label(f"Saved as workbench/{path}").classes("text-[10px] font-mono text-slate-400")
            with ui.row().classes("gap-1"):
                ui.button(icon="download", on_click=lambda: ui.download.content(markdown, name)).props(
                    "flat round dense color=primary").tooltip("Download as Markdown")
                ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")
        with ui.scroll_area().classes("w-full flex-1"):
            # Headings at reading size: a record has dozens of them
            ui.markdown(markdown).classes(
                "w-full px-4 py-2 text-sm text-slate-800 break-words "
                "[&_h1]:text-xl [&_h1]:font-bold [&_h2]:text-base [&_h2]:font-bold [&_h2]:mt-5 "
                "[&_h2]:border-b [&_h2]:border-slate-200 [&_h3]:text-sm [&_h3]:font-bold [&_h3]:mt-4 "
                "[&_pre]:text-xs [&_pre]:max-h-80 [&_pre]:overflow-auto [&_table]:text-xs"
            )
    dialog.open()


class FlowResultView:
    def __init__(
        self,
        container: ui.column,
        run: FlowRunState,
        flow_name: str,
        on_open_session: Callable[[str], Awaitable[None]],
        on_retry: Callable[[], Awaitable[None]] | None = None,
        on_record: Callable[[], Awaitable[None]] | None = None,
        api_client: Any = None,
    ) -> None:
        self.api_client = api_client  # for "Take over all" under a built flow
        container.clear()
        with container:
            self._header(container, run, flow_name)
            with ui.column().classes("w-full flex-1 overflow-y-auto gap-3 no-wrap"):
                if run.status is FlowRunStatus.FAILED:
                    self._failed(run, on_retry)
                else:
                    self._output(run, flow_name)
                # Filled by show_documents (needs the API: async)
                self.documents_box = ui.column().classes("w-full gap-1")
                with ui.row().classes("w-full gap-2"):
                    ui.button("Open session in the Workbench", icon="chat",
                              on_click=lambda: on_open_session(run.session_id)).props(
                        "dense flat no-caps color=primary"
                    ).tooltip(f"Continue in chat: session {run.session_id}")
                    ui.button("Files of this run", icon="folder_open",
                              on_click=lambda: bus.emit("open_inspector", {
                                  "mode": "file_browser", "area": "workbench", "path": run.session_id})).props(
                        "dense flat no-caps color=primary"
                    ).tooltip(f"The work folder of session {run.session_id}")
                    if on_record is not None:
                        ui.button("Run record", icon="fact_check", on_click=on_record).props(
                            "dense flat no-caps color=primary"
                        ).tooltip("What happened, step by step: inputs, agent instructions, tool calls with "
                                  "approvals, decisions, your answers, the result")
                self._all_steps(run)

    async def show_documents(self, api_client: Any, run: FlowRunState) -> None:
        """Documents the run's steps created (e.g. a PDF of render_typst),
        as thumbnails that open the preview. All steps count, also those in
        branches and loops: the flow's result may be something else (the
        mail that sent the PDF, or a branch that ended without a result)."""
        documents = find_documents(
            [run.output, run.results, [state.result for state in run.steps.values()]]
        )
        if documents:
            with self.documents_box:
                await render_thumbnails(api_client, documents)

    def _header(self, container: ui.column, run: FlowRunState, flow_name: str) -> None:
        with ui.row().classes(
            "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px]"
        ):
            with ui.row().classes("items-center gap-2"):
                ui.label("RESULT").classes("text-xs font-bold text-slate-400 tracking-wider")
                ui.label(flow_name).classes("text-[10px] font-mono text-slate-400")
            ui.button(icon="close", on_click=lambda: container.set_visibility(False)).props(
                "flat round dense color=grey-7"
            ).tooltip("Close panel")
        color = "positive" if run.status is FlowRunStatus.COMPLETED else "negative"
        with ui.row().classes("w-full items-center gap-2 flex-none"):
            ui.badge(run.status.value, color=color)
            ui.label(
                f"{run.updated_at.astimezone():%d.%m. %H:%M} · {duration_text(run)} · session {run.session_id}"
            ).classes("text-xs text-slate-500")

    def _output(self, run: FlowRunState, flow_name: str) -> None:
        if run.output_error:
            ui.label(f"The flow's output could not be evaluated: {run.output_error}").classes(
                "w-full text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2"
            )
        output, source = run_output(run)
        if output is None:
            ui.label("This run has no result.").classes("text-xs text-slate-500")
            return
        where = (f"from step '{source}'" if source in run.results else f"output: {source}") if source else ""
        text, extension = as_text(output)
        with ui.row().classes("w-full items-center gap-1"):
            ui.label(where).classes("text-xs text-slate-500 flex-1")
            ui.button(icon="content_copy", on_click=lambda: self._copy(text)).props(
                "flat round dense size=sm color=primary"
            ).tooltip("Copy")
            ui.button(icon="download", on_click=lambda: ui.download.content(
                text, f"{run.flow_id}-{run.execution_id[:8]}.{extension}"
            )).props("flat round dense size=sm color=primary").tooltip(f"Download as .{extension}")
        rows = table_rows(output)
        if rows is not None:
            columns = [{"name": k, "label": k, "field": k, "align": "left"} for k in rows[0]]
            ui.table(columns=columns, rows=rows).props("dense flat wrap-cells").classes("w-full text-xs")
        elif isinstance(output, (str, dict)) or table_rows(output) is None and isinstance(output, list):
            # Text as Markdown; data the way a review step shows it (fields,
            # records as tables); copy and download keep the JSON
            ui.markdown(output if isinstance(output, str) else readable(output)).classes(
                "w-full text-sm text-slate-800 bg-white border border-slate-200 rounded-md p-3 "
                "break-words overflow-x-auto"
            )
            if isinstance(output, str):
                # A flow that writes a flow or task (vaf_build_flow): into its editor
                take_over_buttons(output, api_client=self.api_client)
        else:
            ui.code(text, language="json").classes("w-full text-xs")

    @staticmethod
    def _copy(text: str) -> None:
        ui.clipboard.write(text)
        ui.notify("Copied.", color="positive")

    def _failed(self, run: FlowRunState, on_retry: Callable[[], Awaitable[None]] | None) -> None:
        step = failed_step(run)
        with ui.column().classes("w-full gap-1 bg-rose-50 border border-rose-200 rounded-md p-3"):
            ui.label(f"Failed at step '{step}'" if step else "The run failed").classes(
                "text-sm font-bold text-rose-800"
            )
            ui.label(run.error or "").classes("text-xs text-rose-700 whitespace-pre-wrap break-words")
            if on_retry:
                ui.button("Retry at this step", icon="replay", on_click=on_retry).props(
                    "dense no-caps color=negative"
                ).classes("mt-1")

    def _all_steps(self, run: FlowRunState) -> None:
        results = [(step_id, run.results[step_id]) for step_id in run.top_level_steps if step_id in run.results]
        if not results:
            return
        with ui.expansion(f"Results of all steps ({len(results)})", icon="format_list_numbered").classes(
            "w-full border border-slate-200 rounded-lg text-xs"
        ):
            with ui.column().classes("w-full gap-2 p-1"):
                for step_id, value in results:
                    render_value(step_id, value)
