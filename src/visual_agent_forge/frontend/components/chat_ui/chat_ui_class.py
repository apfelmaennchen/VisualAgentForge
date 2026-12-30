from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import nullcontext
from typing import Any, Awaitable, Callable

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient
from visual_agent_forge.frontend.components.chat_ui.file_staging import FileStaging
from visual_agent_forge.schemas.flows import problems_text
from visual_agent_forge.schemas.models import is_cloud_model
from visual_agent_forge.frontend.components.render_message_step import render_message_step
from visual_agent_forge.frontend.components.definition_text import extract_definitions
from visual_agent_forge.frontend.components.chat_ui.render_telemetry import render_extended_telemetry
from visual_agent_forge.frontend.components.definition_files import (
    grouped_options,
    DEFINITIONS_CHANGED,
    add_button,
    create_definition,
    delete_button,
    is_own_event,
    take_over_buttons,
)
from visual_agent_forge.frontend.components import project_events
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.file_preview import find_documents, render_document_chips
from visual_agent_forge.frontend.components.knowledge_sources import render_source_chips
from visual_agent_forge.schemas.knowledge_sources import find_sources
from visual_agent_forge.frontend.components.live_steps_view import LiveStepsView
from visual_agent_forge.frontend.components.chat_ui.session_job_store import SessionJobStore, JobState
from visual_agent_forge.schemas.sessions import SESSION_NAME

# Alt+Enter: a line break at the cursor, as Shift+Enter gives one; the input
# event tells Vue (and so the server) about the new value
NEW_LINE_JS = """(e) => {
    e.preventDefault();
    const t = e.target;
    t.setRangeText("\\n", t.selectionStart, t.selectionEnd, "end");
    t.dispatchEvent(new Event("input", { bubbles: true }));
}"""

# The messages' height: the rest of the column is the top bar and the input bar
FEED_HEIGHT = "h-[calc(100vh-200px)]"
# Seconds between two draws of a streaming job (a chunk arrives far more often)
STREAM_DRAW_INTERVAL = 0.2



# What the "send the problems" button writes for the user; it stays in the
# chat as their message
PROBLEMS_PROMPT = ("The flow check finds these problems in the flow of your last answer:\n\n"
                   "```text\n{problems}\n```\n\nFix them by changing only the places they name; "
                   "keep everything else exactly as it was. Answer with the complete flow again "
                   "(and its new task and agent files, if it has any).")

class ChatUI:
    """NiceGUI Execution Feed component for interacting with the Visual Agent Forge backend."""

    def __init__(
        self,
        api_client: BackendApiClient,
        job_store: SessionJobStore,
        app_instance: Any = None,
        agent_id: str = "vaf_default",
        session_id: str = "default_session",
        on_session_change: Callable[[str], None] | None = None,
        on_agent_change: Callable[[str], None] | None = None,
        header: Callable[[], None] | None = None,
        fixed: bool = False,
        input_addon: Callable[[], None] | None = None,
        prepare_prompt: Callable[[str], Awaitable[str]] | None = None,
        above_feed: Callable[[], None] | None = None,
        task_button: bool = True,
        fresh_runs: bool = False,
        show_beside: bool = False,
    ):
        """`on_session_change` and `on_agent_change` are told the session and
        agent shown (e.g. to open them again next time). A detail view (e.g. Skills) passes `fixed=True`:
        it chooses session and agent itself, the chat hides their selectors
        and shows `header` (drawn into the top bar) instead. `input_addon`
        is drawn into the input bar (e.g. an option), `prepare_prompt` may
        extend the prompt before it is sent (e.g. with the skill's text).
        `above_feed` draws something between the top bar and the messages
        (e.g. a task's input form), sharing the messages' height.
        `fresh_runs`: every message starts in an empty session (the history
        is cleared, attached files stay), so a test run of an agent always
        starts from the same point; `run_task(fresh=True)` does the same
        for one task run. `show_beside`: an answer that has just come in
        shows its first document (or source) in the inspector by itself,
        unless the user opened something there (Trico's view)."""
        self.api_client: BackendApiClient = api_client
        self.job_store: SessionJobStore = job_store
        self.app = app_instance
        self.agent_id = agent_id
        self.session_id = session_id
        self.on_session_change = on_session_change
        self.on_agent_change = on_agent_change
        self.header = header
        self.fixed = fixed
        self.input_addon = input_addon
        self.prepare_prompt = prepare_prompt
        self.above_feed = above_feed
        self.task_button = task_button  # 📋 task as prompt: the Workbench only
        self.fresh_runs = fresh_runs
        self.show_beside = show_beside
        self._show_next = False  # set when a turn ends here: its answer may show beside

        self.messages: list[dict[str, Any]] = []

        # Helper Components
        self.file_staging = FileStaging(self.api_client)

        # Client / Task Management
        self._client: Client | None = None
        self._last_cache_key: tuple | None = None

        # UI Element References
        self.chat_container: ui.column | None = None
        self.live_stream_container: ui.column | None = None
        self._feed_container: ui.column | None = None
        self._drawn_history: tuple | None = None  # _history_key of what the feed shows
        self.input_field: ui.input | None = None
        self.send_button: ui.button | None = None
        self.reset_button: ui.button | None = None
        self.btn_stop: ui.button | None = None

        # Incremental live render state (NOT discarded on every poll tick!)
        self._live_job_id: str | None = None
        self._live_view: LiveStepsView | None = None
        self._pending_finalize: bool = False
        self._finalize_task: asyncio.Task | None = None

        self.agent_select: ui.select | None = None
        self.session_select: ui.select | None = None
        self._known_sessions: list[str] = []
        self.new_session_button: ui.button | None = None
        self.edit_agent_button: ui.button | None = None
        self._checking_jobs = False
        # The server said a job started in this session ("started"), or the
        # event stream connected again ("look"): looked at on the next tick
        self._job_hint: str | None = "look"

        # The store observer is registered in render() (once a client exists)
        # and removed again in dispose().
        self._subscribed: bool = False

    # --- LIFECYCLE MANAGEMENT ---

    async def initialize(self) -> None:
        await self.refresh_all()
        if self.on_session_change:
            # The session actually shown (a remembered one may be gone)
            self.on_session_change(self.session_id)
        if self.on_agent_change:
            self.on_agent_change(self.agent_id)
        await self._follow_running_job()

    async def _follow_running_job(self) -> bool:
        """Shows a job that runs in this session but was started elsewhere
        (an agent step of a flow, another tab) live, like a chat job.
        Called on open, on session switch and when the server says a job
        started here (a flow starts a new job for every agent step). True
        when a job of the session is shown."""
        if self._checking_jobs or self.job_store.get_active_job_for_session(self.session_id):
            return True
        self._checking_jobs = True
        session_id = self.session_id
        try:
            job, err = await self.api_client.jobs.running_in_session(session_id)
        finally:
            self._checking_jobs = False
        if err or not job or session_id != self.session_id:
            return False
        # History first: it holds the job's prompt, the live area follows it
        await self.fetch_remote_history()
        self.job_store.attach(session_id, job["id"], job.get("agent_id") or "")
        self._update_ui_state()
        return True

    def _note_event(self, event: Any) -> None:
        if event is None:
            self._job_hint = self._job_hint or "look"
        elif event.kind == "job_started" and event.session_id == self.session_id:
            self._job_hint = "started"

    async def _apply_events(self) -> None:
        hint, self._job_hint = self._job_hint, None
        if hint and not await self._follow_running_job() and hint == "started":
            # Over before we looked (a model that does not answer): its turn is in the history
            await self.fetch_remote_history()
            self._update_ui_state()

    def dispose(self) -> None:
        """Unsubscribes from the (process-wide) job store. Called when the view
        is switched away or the browser client is deleted; without it every
        ChatUI instance ever created would stay referenced by the store and
        keep receiving callbacks. Safe to call more than once."""
        if self._subscribed:
            self.job_store.unsubscribe(self._poll_store_state)
            project_events.of(self.api_client).unsubscribe(self._note_event)
            bus.off(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = False

    async def _on_definitions_changed(self, data: Any) -> None:
        """Agents created or deleted in this tab (e.g. in the inspector)."""
        if is_own_event(data, self._client) and data["kind"] == "agents":
            # A deleted agent falls back to vaf_default there; a deleted
            # project copy of a built-in agent leaves the agent in place
            await self.fetch_available_agents()

    # --- STORE OBSERVER & MAIN-THREAD POLLING ---


    def _poll_store_state(
        self, session_id=None, job_state=None, *args, **kwargs
    ) -> None:
        """Safe handler for both store subscriber callbacks AND ui.timer."""
        if not self._client or not self._client.has_socket_connection:
            return

        with self._client:
            active_job = self.job_store.get_active_job_for_session(self.session_id)
            current_version = active_job.version if active_job else -1
            status = active_job.status if active_job else "none"

            cache_key = (
                active_job.job_id if active_job else None,
                current_version,
                status,
            )

            # Streamed chunks arrive many times a second; drawing each one
            # floods the browser (and a busy machine loses the connection).
            # The timer draws them at its pace; only a job's end (answer,
            # stop, failure) is drawn at once, before the store drops the job.
            force = kwargs.get("force", False) or (
                job_state is not None
                and session_id == self.session_id
                and (job_state.status != "running" or bool(job_state.final_answer))
            )

            if job_state is not None and not force:
                # A token from the store: the timer draws it. Drawing here,
                # on every token, re-rendered all steps' Markdown each time;
                # with a long tool result the stream fell hours behind
                return
            if force or self._last_cache_key != cache_key:
                self._last_cache_key = cache_key
                self._update_ui_state()

    def _update_ui_state(self) -> None:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        is_running = active_job is not None and active_job.status == "running"

        self._set_inputs_enabled(not is_running)
        self._render_messages()
        self._render_live_job(active_job)

    # --- EVENT BUS EMITTERS ---

    def _emit_inspector_event(
        self, mode: str, payload: dict[str, Any] | None = None
    ) -> None:
        event_data = {
            "mode": mode,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
        }
        if payload and isinstance(payload, dict):
            event_data.update(payload)

        bus.emit("open_inspector", event_data)


    async def _offer_flow_check(self, row: ui.row, flow_text: str, task_files: list[str],
                                agent_files: list[str]) -> None:
        """Checks the flow of the newest answer with the task and agent files it brings;
        with errors, a button sends them to the agent as a message of the
        user (visible in the chat)."""
        problems, err = await self.api_client.flows.check(flow_text, whole=True, task_files=task_files,
                                                          agent_files=agent_files)
        errors = [p for p in problems or [] if p.severity == "error"]
        if err or not errors or not row._is_safe_to_interact():
            return
        report = problems_text(problems or [])
        with row:
            ui.label(f"The check finds {len(errors)} error(s)").classes("text-xs text-red-700") \
                .tooltip(report)
            ui.button("Send the problems to the agent", icon="build",
                      on_click=lambda: self._send_problems(report)) \
                .props("dense flat no-caps color=negative").tooltip(report)

    async def _send_problems(self, report: str) -> None:
        active = self.job_store.get_active_job_for_session(self.session_id)
        if not self.input_field or (active is not None and active.status == "running"):
            return
        self.input_field.set_value(PROBLEMS_PROMPT.format(problems=report))
        await self.submit_prompt()

    def _emit_edit_agent(self) -> None:
        self._emit_inspector_event(mode="agent_config")

    async def _create_agent(self) -> None:
        options = list(self.agent_select.options) if self.agent_select else []
        slug = await create_definition(self.api_client, "agents", options)
        if not slug:
            return
        await self.fetch_available_agents()
        self.agent_id = slug
        if self.agent_select and self.agent_select._is_safe_to_interact():
            self.agent_select.set_value(slug)
        self._emit_edit_agent()

    def _scroll_to_bottom(self, follow: bool = False) -> None:
        """`follow`: only if the feed is already at the bottom, so a user
        who scrolled up to read an earlier step stays there while it streams."""
        feed = self._feed_container
        if feed and feed._is_safe_to_interact():
            near = "el.scrollHeight - el.scrollTop - el.clientHeight < 150" if follow else "true"
            feed.client.run_javascript(
                f"const el = getHtmlElement({feed.id}); "
                f"if (el && {near}) el.scrollTo({{top: el.scrollHeight, behavior: 'instant'}});"
            )

    # --- WORKBENCH ACTIONS ---

    async def stop_execution(self) -> None:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        if not active_job:
            return

        # Set the status BEFORE the cancel request so _stream_worker reliably
        # treats the dropped connection as an intended cancellation (race),
        # AND so _render_live_job automatically triggers _finalize_after_job
        # (reloads history, renders it, then clears the live area).
        active_job.status = "cancelled"
        self._update_ui_state()

        _, err = await self.api_client.jobs.cancel(active_job.job_id)
        if err:
            ui.notify(f"⚠️ Error cancelling job: {err}", color="warning")
        else:
            ui.notify("Job execution cancelled.", color="info")

    async def clear_session(self) -> None:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        if active_job and active_job.status == "running":
            ui.notify(
                "Cannot delete the session while a job is running in it.", color="warning"
            )
            return

        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[380px]"):
            ui.label(f"Delete the session '{self.session_id}'?").classes("text-sm font-bold")
            ui.label(
                "Its messages and the files in its work folder are deleted; facts in "
                "the project memory stay."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return

        kept, err = await self.api_client.sessions.clear_history(self.session_id)
        if err:
            ui.notify(f"⚠️ Error deleting the session: {err}", color="negative")
            return

        self.messages.clear()
        self.file_staging.clear()
        self._update_ui_state()

        if kept:
            names = ", ".join(kept[:3]) + (f" and {len(kept) - 3} more" if len(kept) > 3 else "")
            ui.notify(
                f"Session deleted. {len(kept)} file(s) could not be deleted, probably open "
                f"in another program: {names} (in the project's .forge/workbench folder).",
                color="warning", multi_line=True, timeout=10000,
            )
        else:
            ui.notify("Session deleted.", color="positive")
        await self.fetch_available_sessions()

    async def refresh_all(self) -> None:
        await self.fetch_available_agents()
        await self.fetch_available_sessions()
        await self.fetch_remote_history()
        self._update_ui_state()
        ui.notify("Workspace reloaded.", color="info")

    async def fetch_available_agents(self) -> None:
        agents, err = await self.api_client.agents.fetch_available()
        if err:
            ui.notify(f"⚠️ Agents error: {err}", color="warning")
            return

        if agents and self.agent_select and self.agent_select._is_safe_to_interact():
            # Grouped by the sub-folder of agents/ a file sits in
            paths, _ = await self.api_client.files.definition_paths("agents")
            self.agent_select.options = grouped_options({a: a for a in agents}, paths or {})
            if self.agent_id not in agents and len(agents) > 0:
                # A remembered agent may have been deleted meanwhile
                self.agent_id = "vaf_default" if "vaf_default" in agents else agents[0]
                self.agent_select.value = self.agent_id
            else:
                self.agent_select.update()

    async def fetch_available_sessions(self) -> None:
        if self.fixed:
            return  # the detail view chose the session, e.g. a new skill's
        sessions, err = await self.api_client.sessions.fetch_available()
        if err:
            ui.notify(f"⚠️ Session error: {err}", color="warning")
            return

        if self.session_select and self.session_select._is_safe_to_interact():
            self._known_sessions = list(sessions)
            # Sessions are listed once they have a turn: a new or not yet used
            # one (e.g. Trico's before the first message) stays open, empty,
            # instead of jumping to another session
            if self.session_id not in sessions:
                sessions = [*sessions, self.session_id]
            self.session_select.options = sessions
            self.session_select.update()

    async def fetch_remote_history(self, max_turns: int = 10) -> None:
        messages, err = await self.api_client.sessions.fetch_history(
            session_id=self.session_id,
            max_turns=max_turns,
        )

        if err:
            ui.notify(f"⚠️ History error: {err}", color="warning")
            return

        self.messages.clear()
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content", "")
            steps = msg.get("steps") or []
            telemetry = msg.get("telemetry")

            if role == "user":
                self.messages.append({"role": "user", "content": content})
            elif role == "script":
                self.messages.append(flow_step_message(content, steps))
            elif role in ("assistant", "agent"):
                self.messages.append(
                    {
                        "role": "assistant",
                        "content": content,
                        "turn_sequence": steps,
                        "telemetry": telemetry,
                        "status": msg.get("status") or "completed",
                    }
                )

    def _set_inputs_enabled(self, enabled: bool = True) -> None:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        is_running = active_job is not None and active_job.status == "running"
        input_state = enabled and not is_running

        elements_map = [
            (self.input_field, input_state),
            (self.send_button, input_state),
            (self.reset_button, input_state),
            (self.new_session_button, True),
            (self.agent_select, True),
            (self.session_select, True),
            (self.edit_agent_button, True),
            (self.btn_stop, is_running),
        ]

        for elem, state in elements_map:
            if (
                elem
                and hasattr(elem, "_is_safe_to_interact")
                and elem._is_safe_to_interact()
            ):
                elem.set_enabled(state)

    def _history_key(self, job_is_live: bool) -> tuple:
        """What the drawn history depends on: unchanged, a redraw would only
        throw away what the user opened (and make the feed jump)."""
        return (
            self.session_id,
            job_is_live,
            tuple(
                (m.get("role"), m.get("status"), m.get("content"), len(m.get("turn_sequence") or []))
                for m in self.messages
            ),
        )

    def _render_messages(self) -> None:
        if not self.chat_container or not self.chat_container._is_safe_to_interact():
            return

        # A running turn saves its steps as they happen; while its job is
        # shown live below, the saved copy would show them twice
        # (also while a stopped job's live area waits for its closed turn)
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        job_is_live = (
            active_job is not None and active_job.status == "running"
        ) or self._live_job_id is not None
        key = self._history_key(job_is_live)
        if key == self._drawn_history:
            return
        self._drawn_history = key

        with self.chat_container:
            self.chat_container.clear()

            # The newest answer's flow gets checked (older ones were replaced)
            newest = next((m for m in reversed(self.messages) if m.get("role") not in ("user", "flow_step")), None)
            # Render DB history (past turns, and running ones of other processes)
            for msg in self.messages:
                role = msg.get("role")
                is_user = role == "user"
                status = msg.get("status") or "completed"
                if status == "running" and job_is_live:
                    continue

                if role == "flow_step":
                    render_flow_step(msg)
                    continue
                if is_user:
                    with ui.row().classes("w-full justify-end my-1"):
                        with ui.column().classes(
                            "max-w-[85%] bg-white border border-slate-200 "
                            "rounded-lg p-3 shadow-xs gap-1 break-words overflow-hidden"
                        ):
                            ui.label("USER").classes(
                                "text-[10px] font-bold text-slate-400 tracking-wider font-mono"
                            )
                            ui.markdown(msg.get("content", "")).classes(
                                "text-sm text-slate-800 break-words whitespace-pre-wrap "
                                "[&_pre]:whitespace-pre-wrap [&_pre]:break-words"
                            )
                else:
                    telemetry = msg.get("telemetry") or {}
                    agent_name = telemetry.get("agent_id") or self.agent_id
                    job_id = telemetry.get("job_id")
                    flow_id = telemetry.get("flow_id")
                    flow_exec_id = telemetry.get("flow_exec_id")

                    audit_parts = [f"AGENT: {agent_name}"]
                    if is_cloud_model(telemetry.get("model")):
                        # Visible record that this answer was computed on ollama.com
                        audit_parts.append(f"☁ CLOUD: {telemetry.get('model')}")
                    if job_id:
                        audit_parts.append(f"JOB: {job_id[:8] if len(job_id) > 8 else job_id}")
                    if flow_id:
                        audit_parts.append(f"FLOW: {flow_id}")
                    if flow_exec_id:
                        audit_parts.append(f"EXEC: {flow_exec_id[:8] if len(flow_exec_id) > 8 else flow_exec_id}")

                    audit_label = " | ".join(audit_parts)

                    with ui.column().classes(
                        "w-full min-w-0 items-stretch gap-2 my-2 border-l-2 "
                        "border-slate-300 pl-3 py-1 overflow-x-hidden"
                    ):
                        ui.label(audit_label).classes(
                            "text-[10px] font-bold text-slate-500 tracking-wider font-mono"
                        )

                        turn_sequence = msg.get("turn_sequence", [])
                        if turn_sequence:
                            for step in turn_sequence:
                                render_message_step(step, is_active=False)
                        if status == "running":
                            render_message_step({
                                "type": "notice", "status": "running",
                                "content": "Still running or being stopped; reload to see how it ends.",
                            })

                        content = msg.get("content")
                        if content:
                            with ui.card().classes(
                                "w-full min-w-0 p-4 bg-sky-50/70 border border-sky-200 "
                                "rounded-lg text-slate-900 shadow-xs overflow-hidden"
                            ):
                                with ui.row().classes(
                                    "items-center gap-2 mb-2 w-full border-b "
                                    "border-sky-100 pb-2"
                                ):
                                    ui.icon("smart_toy", color="primary").classes(
                                        "text-lg"
                                    )
                                    ui.label("FINAL ANSWER" if status == "completed" else "PARTIAL ANSWER").classes(
                                        "font-bold text-xs uppercase text-sky-900 tracking-wider"
                                    )
                                ui.markdown(content).classes(
                                    "w-full min-w-0 text-sm leading-relaxed "
                                    "text-slate-800 break-words whitespace-pre-wrap overflow-wrap-anywhere"
                                )
                                take_over_buttons(content)
                                found = extract_definitions(content)
                                flows = [text for kind, text in found if kind == "flow"]
                                if flows and msg is newest and status == "completed" and not job_is_live:
                                    brought = {k: [t for kind, t in found if kind == k] for k in ("task", "agent")}
                                    with ui.row().classes("self-end items-center gap-2") as row:
                                        ui.timer(0.01, lambda r=row, f=flows[0], b=brought: self._offer_flow_check(
                                            r, f, b["task"], b["agent"]), once=True)

                        # Documents the turn created: shown in the inspector on click
                        documents = find_documents([turn_sequence, content])
                        render_document_chips(documents)
                        # Knowledge files the answer drew on: their chunks in the inspector
                        sources = find_sources(turn_sequence)
                        render_source_chips(sources)
                        if msg is newest and self._show_next:
                            self._show_next = False
                            self._show_beside(documents, sources)

                        if telemetry and status == "completed" and "phases" in telemetry:
                            # Unfinished turns only carry their job's ids
                            render_extended_telemetry(telemetry, self.api_client)

        self._scroll_to_bottom()

    def _reset_live_job(self) -> None:
        """Cleanly discards the live area (job finished/cancelled/session switched)."""
        if self.live_stream_container and self.live_stream_container._is_safe_to_interact():
            with self.live_stream_container:
                self.live_stream_container.clear()
        self._live_job_id = None
        self._live_view = None

    async def _finalize_after_job(self, finished_job_id: str, job_session_id: str) -> None:
        """Runs AFTER the job has ended: reloads and renders the DB history and
        only THEN clears the live area. Otherwise the final answer would
        briefly disappear before the history has caught up.
        """
        try:
            # Only relevant if we are still in (or have switched back to)
            # the same session.
            if self.session_id == job_session_id:
                await self.fetch_remote_history()
                # A stopped job closes its turn when its model call returns;
                # wait a little for that instead of showing it as running
                for _ in range(10):
                    if not self.messages or self.messages[-1].get("status") != "running":
                        break
                    await asyncio.sleep(0.5)
                    await self.fetch_remote_history()
        finally:
            if self._client and self._client.has_socket_connection:
                with self._client:
                    # Only clean up/render if no newer job has taken over the
                    # live area in the meantime.
                    if self._live_job_id == finished_job_id:
                        self._show_next = self.show_beside
                        # Live area first: a turn still saved as running is
                        # only drawn from the history once it is gone
                        self._reset_live_job()
                        if self.session_id == job_session_id:
                            self._render_messages()
                    self._pending_finalize = False
                    self._update_ui_state()
            else:
                self._pending_finalize = False

    async def _decide_approval(
        self, job_id: str, approval_id: str, approved: bool, comment: str | None
    ) -> str | None:
        return await self.api_client.jobs.decide_approval(job_id, approval_id, approved, comment)

    def _render_live_job(self, active_job: JobState | None) -> None:
        """Renders the running job INCREMENTALLY into its own persistent
        container — unlike _render_messages(), nothing is thrown away and
        rebuilt on every poll tick. New steps are appended (collapsing the
        previous ones), existing steps only get their content updated
        (set_content), so streaming is actually visible inside a container.
        This also keeps the order stable.
        """
        if (
            not self.live_stream_container
            or not self.live_stream_container._is_safe_to_interact()
        ):
            return

        if active_job is None or active_job.status != "running":
            if self._live_job_id is not None and not self._pending_finalize:
                # IMPORTANT: don't clear right away! Reload and render the DB
                # history first, otherwise the final answer disappears until
                # the session is reloaded manually.
                self._pending_finalize = True
                self._finalize_task = asyncio.create_task(
                    self._finalize_after_job(self._live_job_id, self.session_id)
                )
            return

        # New job (just started, or switched into a running session)
        # -> rebuild the container once, afterwards only change incrementally.
        if active_job.job_id != self._live_job_id:
            if any(m.get("status") == "running" for m in self.messages):
                # The history was drawn before the job was followed: drop the
                # saved copy of its steps, the live area shows them now
                self._render_messages()
            with self.live_stream_container:
                self.live_stream_container.clear()
                with ui.column().classes(
                    "w-full min-w-0 items-stretch gap-2 my-2 border-l-2 "
                    "border-sky-400 pl-3 py-1 overflow-x-hidden"
                ):
                    header_label = (
                        f"AGENT: {active_job.agent_id} | JOB: {active_job.job_id[:8]}"
                    )
                    ui.label(f"{header_label} — EXECUTING").classes(
                        "text-[10px] font-bold text-sky-600 tracking-wider font-mono"
                    )
                    steps_container = ui.column().classes(
                        "w-full min-w-0 items-stretch gap-2 p-0 m-0 overflow-x-hidden"
                    )
            self._live_job_id = active_job.job_id
            self._live_view = LiveStepsView(steps_container, self._decide_approval, answer_title="Final answer")

        if self._live_view is None:
            return
        # The store keeps the answer apart from the steps (it arrives with the stop event)
        self._live_view.update(active_job.steps, answer=active_job.final_answer or None)
        self._scroll_to_bottom(follow=True)

    def prefill(self, text: str) -> None:
        """Puts a question into the message field (a start from the inspector)."""
        if self.input_field:
            self.input_field.set_value(text)
            self.input_field.run_method("focus")

    @staticmethod
    def _show_beside(documents: list[tuple[str, str]], sources: list[Any]) -> None:
        # auto: never over a file the user opened in the inspector
        if documents:
            folder, path = documents[0]
            bus.emit("open_inspector", {"mode": "file_preview", "folder": folder, "path": path, "auto": True})
        elif sources:
            bus.emit("open_inspector", {"mode": "knowledge_source", "path": sources[0].path,
                                        "chunk_id": sources[0].chunk_id, "auto": True})

    async def _load_task(self) -> None:
        # Imported here: the dialog uses the flow form widgets, which import the chat's step rendering
        from visual_agent_forge.frontend.components.chat_ui.task_prompt import choose_task_prompt

        prompt = await choose_task_prompt(self.api_client)
        if not prompt or not self.input_field:
            return
        # Text typed before stays in front of the task
        current = (self.input_field.value or "").strip()
        self.input_field.set_value(f"{current}\n\n{prompt}" if current else prompt)
        self.input_field.run_method("focus")

    async def submit_prompt(self) -> None:
        if not self.input_field:
            return

        user_text = (self.input_field.value or "").strip()
        if not user_text and not self.file_staging.staged_files:
            return

        bound_agent_id = self.agent_id
        user_text_cache = self.input_field.value
        self.input_field.value = ""

        full_payload = self.file_staging.prepare_user_payload(
            user_text_cache, self.session_id
        )
        if self.prepare_prompt:
            full_payload = await self.prepare_prompt(full_payload)
        if not await self._start_fresh():
            self.input_field.value = user_text_cache
            return

        user_msg = {"role": "user", "content": full_payload}
        self.messages.append(user_msg)
        self._update_ui_state()

        try:
            await self.job_store.start_and_listen_job(
                session_id=self.session_id,
                agent_id=bound_agent_id,
                prompt=full_payload,
            )
        except Exception as err:
            ui.notify(f"Cannot start job: {err}", color="negative")
            if user_msg in self.messages:
                self.messages.remove(user_msg)
            self._update_ui_state()

    async def _start_fresh(self, fresh: bool = False) -> bool:
        """With `fresh_runs` (or `fresh`), clears the session's history
        before a run (the attached files stay). False if that failed: the
        run does not start on an old history unnoticed."""
        if not (self.fresh_runs or fresh) or not self.messages:
            return True
        _, err = await self.api_client.sessions.clear_history(self.session_id, keep_files=True)
        if err:
            ui.notify(f"⚠️ Could not reset the test session: {err}", color="negative")
            return False
        self.messages.clear()
        self._update_ui_state()
        return True

    def is_running(self) -> bool:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        return active_job is not None and active_job.status == "running"

    async def run_task(
        self, task_id: str, inputs: dict[str, Any], label: str, agent_id: str | None = None,
        fresh: bool = False,
    ) -> None:
        """Runs a task like a flow step (its prompt, inputs and answer
        format) in this chat's session; `label` stands for the prompt until
        the history shows the rendered one."""
        if self.is_running():
            ui.notify("A job is running in this session.", color="warning")
            return
        if not await self._start_fresh(fresh):
            return
        user_msg = {"role": "user", "content": label}
        self.messages.append(user_msg)
        self._update_ui_state()
        try:
            await self.job_store.start_and_listen_job(
                session_id=self.session_id, agent_id=agent_id or self.agent_id,
                task_id=task_id, task_inputs=inputs,
            )
        except Exception as err:
            ui.notify(f"Cannot start job: {err}", color="negative")
            if user_msg in self.messages:
                self.messages.remove(user_msg)
            self._update_ui_state()

    async def switch_session(self, session_id: str | None) -> None:
        """Shows another session (its history and a job running in it);
        views with their own session per item (a task, a skill) call this."""
        if not session_id or session_id == self.session_id:
            return

        self.session_id = str(session_id)
        self.file_staging.clear()
        if self.on_session_change:
            self.on_session_change(self.session_id)

        await self.fetch_remote_history()
        self._update_ui_state()
        await self._follow_running_job()

    async def _on_session_selected(self, value: Any) -> None:
        """A session from the list, or a typed name: a new one must be a plain
        name (it becomes a folder in the workbench)."""
        name = str(value or "").strip()
        known = set(self._known_sessions) | {self.session_id}
        if name and name not in known and not SESSION_NAME.fullmatch(name):
            ui.notify(f"'{name}' is not a session name: letters, digits, '-', '_' and '.' only.", color="warning")
            if self.session_select:
                self.session_select.options = [o for o in self.session_select.options if o != value]
                self.session_select.value = self.session_id
            return
        await self.switch_session(name)

    async def _on_agent_changed(self, e: Any) -> None:
        val = e.value if hasattr(e, "value") else e
        if not val:
            return
        self.agent_id = str(val)
        if self.on_agent_change:
            self.on_agent_change(self.agent_id)
        await self._open_agent_session()

    async def _open_agent_session(self) -> None:
        """An agent with its own conversation (`session:` in its file, e.g.
        Trico) opens it when picked; created on first use. Views that choose
        their session themselves (`fixed`) keep theirs."""
        if self.fixed:
            return
        config, _ = await self.api_client.agents.fetch_config(self.agent_id)
        session = config.session if config else None
        if not session or session == self.session_id:
            return
        if self.session_select and self.session_select._is_safe_to_interact():
            options = list(self.session_select.options)
            if session not in options:
                self.session_select.options = [*options, session]
            self.session_select.value = session  # switches via its on_change
        else:
            await self.switch_session(session)

    async def _create_new_session(self) -> None:
        new_session_id = f"session-{str(uuid.uuid4())[:8]}"

        options = list(self.session_select.options) if self.session_select else []
        if new_session_id not in options:
            options.append(new_session_id)

        if self.session_select and self.session_select._is_safe_to_interact():
            self.session_select.options = options
            self.session_select.value = new_session_id

        await self.switch_session(new_session_id)

    def render(self) -> None:
        self._client = ui.context.client
        self._drawn_history = None  # new containers: nothing drawn yet
        if not self._subscribed:
            self.job_store.subscribe(self._poll_store_state)
            project_events.of(self.api_client).subscribe(self._note_event)
            bus.on(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = True
            self._client.on_delete(self.dispose)

        # Polling timer so live events are rendered smoothly on the main thread
        ui.timer(STREAM_DRAW_INTERVAL, self._poll_store_state)
        # Jobs started elsewhere in this session (flow steps): the server says so
        ui.timer(0.3, self._apply_events)

        with ui.column().classes("w-full h-full p-0 gap-1.5 flex-col items-stretch"):
            # --- TOP CONTROL BAR (without project selector) ---
            with ui.row().classes(
                "w-full items-center bg-slate-100 p-2 rounded-lg "
                "border border-slate-200 gap-2 shadow-xs flex-none flex-nowrap"
            ):
                if self.header:
                    self.header()
                # SESSION SELECT
                self.session_select = (
                    ui.select(
                        options=[self.session_id],
                        value=self.session_id,
                        label="Session Context",
                        with_input=True,
                        # A typed name opens that session, or starts it (e.g. "trico")
                        new_value_mode="add-unique",
                        on_change=lambda e: self._on_session_selected(e.value),
                    )
                    .props("dense options-dense outlined bg-white")
                    .classes("flex-[1.5] min-w-[180px]")
                    .tooltip("Pick a session, or type a name to open or start one")
                )

                with self.session_select.add_slot("append"):
                    self.reset_button = delete_button(
                        None, "Delete the session: history and work folder"
                    ).on("click.stop", self.clear_session)

                    self.new_session_button = (
                        ui.button(
                            icon="add_circle",
                            on_click=self._create_new_session,
                        )
                        .props("flat round dense color=primary size=sm")
                        .tooltip("Create new session")
                    )

                # AGENT SELECT
                self.agent_select = (
                    ui.select(
                        options=[self.agent_id],
                        value=self.agent_id,
                        label="Agent",
                        on_change=self._on_agent_changed,
                    )
                    .props("dense options-dense outlined bg-white")
                    .classes("flex-1 min-w-[150px]")
                )

                with self.agent_select.add_slot("append"):
                    self.edit_agent_button = (
                        ui.button(
                            icon="preview",
                        )
                        .props("flat round dense color=primary size=sm")
                        .tooltip("Open agent in the inspector")
                        .on("click.stop", self._emit_edit_agent)
                    )
                    add_button("New agent").on("click.stop", self._create_agent)
                if self.fixed:
                    self.session_select.set_visibility(False)
                    self.agent_select.set_visibility(False)

                # MEDIA PLAYER CONTROL BOX (Stop Button)
                with ui.row().classes(
                    "items-center gap-0.5 bg-white border border-slate-300 rounded-md p-1 shadow-xs ml-auto flex-none"
                ):
                    self.btn_stop = (
                        ui.button(
                            icon="stop",
                            on_click=self.stop_execution,
                        )
                        .props("flat round dense color=negative size=md")
                        .tooltip("Stop Execution")
                    )
                    self.btn_stop.set_enabled(False)

                # FILES of this session, in the inspector
                ui.button(
                    icon="folder_open",
                    on_click=lambda: bus.emit("open_inspector", {
                        "mode": "file_browser", "area": "workbench", "path": self.session_id}),
                ).props("flat round dense color=grey-7").tooltip(
                    "Files of this session"
                ).classes("flex-none")

                # REFRESH WORKSPACE
                ui.button(
                    icon="refresh",
                    on_click=self.refresh_all,
                ).props("flat round dense color=grey-7").tooltip(
                    "Reload workspace"
                ).classes("flex-none")

            # Something above the messages (a task's form) shares the feed's
            # height with it, so the input bar sits where it does in every view
            # and the messages grow when it is hidden
            with ui.column().classes(
                f"w-full {FEED_HEIGHT} p-0 gap-1.5 no-wrap items-stretch"
            ) if self.above_feed else nullcontext():
                if self.above_feed:
                    self.above_feed()

                # --- EXECUTION FEED CONTAINER ---
                with ui.column().classes(
                    f"w-full {'flex-1 min-h-[160px]' if self.above_feed else FEED_HEIGHT} "
                    "overflow-y-auto p-3 bg-slate-50 border border-slate-200 rounded-lg gap-3 items-stretch no-wrap"
                ) as self._feed_container:
                    self.chat_container = ui.column().classes(
                        "w-full gap-3 items-stretch p-0 m-0"
                    )
                    self.live_stream_container = ui.column().classes(
                        "w-full gap-3 items-stretch p-0 m-0"
                    )

            # --- FILE CHIPS CONTAINER ---
            file_container = ui.row().classes("w-full gap-2 items-center empty:hidden")
            self.file_staging.set_container(file_container)

            # --- INPUT BAR ---
            with ui.row().classes(
                "w-full items-center gap-2 bg-white p-2 border border-slate-300 "
                "rounded-lg shadow-sm flex-none"
            ):
                uploader = ui.upload(
                    on_upload=lambda e: self.file_staging.handle_upload(
                        e, self.session_id
                    ),
                    # The uploader stays for the page and refuses a file it
                    # already holds (same name, size, date): the same file in
                    # the next session did nothing until a reload (2026-12-22)
                    on_multi_upload=lambda: uploader.reset(),
                    multiple=True,
                    auto_upload=True,
                ).classes("hidden")

                ui.button(
                    icon="attach_file",
                    on_click=lambda: uploader.run_method("pickFiles"),
                ).props("flat round dense color=grey-7").tooltip("Attach files")
                if self.task_button:
                    ui.button(icon="assignment", on_click=self._load_task).props(
                        "flat round dense color=grey-7"
                    ).tooltip("Task as prompt: choose a task and fill in its inputs")

                # Multi-line (task prompts, pasted text): Enter sends,
                # Shift+Enter starts a new line (the browser's own), and so
                # does Alt+Enter (the browser does nothing with it)
                self.input_field = (
                    ui.textarea(placeholder="Type message or attach files...")
                    .props("borderless dense autogrow rows=1")
                    .classes("flex-grow px-2 max-h-60 overflow-y-auto")
                    .tooltip("Enter sends · Shift+Enter or Alt+Enter: new line")
                )
                self.input_field.on("keydown.enter.exact.prevent", self.submit_prompt)
                self.input_field.on("keydown.enter.alt", js_handler=NEW_LINE_JS)
                if self.input_addon:
                    self.input_addon()

                self.send_button = ui.button(
                    icon="send", on_click=self.submit_prompt
                ).props("round flat color=primary")


FLOW_STEP_KINDS = {"script": ("terminal", "Script step"), "tool": ("build", "Tool step"),
                   "decision": ("rule", "Decision step")}


def flow_step_message(content: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    """A flow step without an agent, as its session keeps it (role 'script':
    '[<kind> <name>] <output>', the step's inputs in its steps)."""
    step = steps[0] if steps and isinstance(steps[0], dict) else {}
    kind = str(step.get("type") or "script_execution").removesuffix("_execution")
    name = str(step.get(kind) or step.get("script_name") or "")
    output = content.split("] ", 1)[1] if content.startswith("[") and "] " in content else content
    return {"role": "flow_step", "kind": kind if kind in FLOW_STEP_KINDS else "script", "name": name,
            "inputs": step.get("inputs"), "output": output}


def render_flow_step(msg: dict[str, Any]) -> None:
    """A tool, script or decision step of a flow run in this session: what it
    got and what it gave, collapsed (the flow view has the run)."""
    icon, label = FLOW_STEP_KINDS.get(msg["kind"], FLOW_STEP_KINDS["script"])
    with ui.column().classes("w-full min-w-0 gap-1 my-1 border-l-2 border-slate-300 pl-3"):
        with ui.expansion(f"{label} · {msg['name']}", icon=icon).props(
                'dense header-class="text-xs text-slate-700 font-semibold"').classes(
                "w-full bg-slate-100 border border-slate-200 rounded-lg"):
            with ui.column().classes("w-full p-2 gap-1 text-xs min-w-0 overflow-x-auto"):
                if msg.get("inputs"):
                    ui.label("Inputs").classes("font-bold text-slate-600")
                    ui.label(json.dumps(msg["inputs"], ensure_ascii=False, indent=2)).classes(
                        "w-full whitespace-pre-wrap break-words font-mono text-[11px] bg-white p-2 rounded")
                ui.label("Result").classes("font-bold text-slate-600")
                ui.label(msg.get("output") or "(empty)").classes(
                    "w-full whitespace-pre-wrap break-words font-mono text-[11px] bg-white p-2 rounded")

