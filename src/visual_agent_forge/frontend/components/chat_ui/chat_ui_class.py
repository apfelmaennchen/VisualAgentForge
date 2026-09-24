from __future__ import annotations

import asyncio
import uuid
from contextlib import nullcontext
from typing import Any, Awaitable, Callable

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient
from visual_agent_forge.frontend.components.chat_ui.file_staging import FileStaging
from visual_agent_forge.frontend.components.approval_card import ApprovalCard
from visual_agent_forge.schemas.models import is_cloud_model
from visual_agent_forge.frontend.components.chat_ui.render_message_step import render_message_step
from visual_agent_forge.frontend.components.definition_text import extract_definition, name_of
from visual_agent_forge.frontend.components.chat_ui.render_telemetry import render_extended_telemetry
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    definition_slug,
    add_button,
    create_definition,
    delete_button,
    is_own_event,
)
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.chat_ui.session_job_store import SessionJobStore, JobState

# The messages' height: the rest of the column is the top bar and the input bar
FEED_HEIGHT = "h-[calc(100vh-200px)]"


class ChatUI:
    """NiceGUI Execution Feed component for interacting with the Visual Agent Forge backend."""

    def __init__(
        self,
        api_client: BackendApiClient,
        job_store: SessionJobStore,
        app_instance: Any = None,
        agent_id: str = "default_agent",
        session_id: str = "default_session",
        on_session_change: Callable[[str], None] | None = None,
        header: Callable[[], None] | None = None,
        fixed: bool = False,
        input_addon: Callable[[], None] | None = None,
        prepare_prompt: Callable[[str], Awaitable[str]] | None = None,
        above_feed: Callable[[], None] | None = None,
        task_button: bool = True,
    ):
        """`on_session_change` is told the session shown (e.g. to open it
        again next time). A detail view (e.g. Skills) passes `fixed=True`:
        it chooses session and agent itself, the chat hides their selectors
        and shows `header` (drawn into the top bar) instead. `input_addon`
        is drawn into the input bar (e.g. an option), `prepare_prompt` may
        extend the prompt before it is sent (e.g. with the skill's text).
        `above_feed` draws something between the top bar and the messages
        (e.g. a task's input form), sharing the messages' height."""
        self.api_client: BackendApiClient = api_client
        self.job_store: SessionJobStore = job_store
        self.app = app_instance
        self.agent_id = agent_id
        self.session_id = session_id
        self.on_session_change = on_session_change
        self.header = header
        self.fixed = fixed
        self.input_addon = input_addon
        self.prepare_prompt = prepare_prompt
        self.above_feed = above_feed
        self.task_button = task_button  # 📋 task as prompt: the Workbench only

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
        self.input_field: ui.input | None = None
        self.send_button: ui.button | None = None
        self.reset_button: ui.button | None = None
        self.btn_stop: ui.button | None = None

        # Incremental live render state (NOT discarded on every poll tick!)
        self._live_job_id: str | None = None
        self._live_steps_container: ui.column | None = None
        self._live_rendered_steps: list[dict[str, Any]] = []
        self._live_final_md: ui.markdown | None = None
        self._live_final_text: str | None = None
        self._pending_finalize: bool = False
        self._finalize_task: asyncio.Task | None = None

        self.agent_select: ui.select | None = None
        self.session_select: ui.select | None = None
        self.new_session_button: ui.button | None = None
        self.edit_agent_button: ui.button | None = None
        self._checking_jobs = False

        # The store observer is registered in render() (once a client exists)
        # and removed again in dispose().
        self._subscribed: bool = False

    # --- LIFECYCLE MANAGEMENT ---

    async def initialize(self) -> None:
        await self.refresh_all()
        if self.on_session_change:
            # The session actually shown (a remembered one may be gone)
            self.on_session_change(self.session_id)
        await self._follow_running_job()

    async def _follow_running_job(self) -> None:
        """Shows a job that runs in this session but was started elsewhere
        (an agent step of a flow, another tab) live, like a chat job.
        Called on open, on session switch and by a timer while idle: a flow
        starts a new job for every agent step."""
        if self._checking_jobs or self.job_store.get_active_job_for_session(self.session_id):
            return
        self._checking_jobs = True
        session_id = self.session_id
        try:
            job, err = await self.api_client.jobs.running_in_session(session_id)
        finally:
            self._checking_jobs = False
        if err or not job or session_id != self.session_id:
            return
        # History first: it holds the job's prompt, the live area follows it
        await self.fetch_remote_history()
        self.job_store.attach(session_id, job["id"], job.get("agent_id") or "")
        self._update_ui_state()

    def dispose(self) -> None:
        """Unsubscribes from the (process-wide) job store. Called when the view
        is switched away or the browser client is deleted; without it every
        ChatUI instance ever created would stay referenced by the store and
        keep receiving callbacks. Safe to call more than once."""
        if self._subscribed:
            self.job_store.unsubscribe(self._poll_store_state)
            bus.off(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = False

    async def _on_definitions_changed(self, data: Any) -> None:
        """Agents created or deleted in this tab (e.g. in the inspector)."""
        if is_own_event(data, self._client) and data["kind"] == "agents":
            if data["action"] == "deleted" and data["name"] == self.agent_id:
                self.agent_id = "default_agent"
                if self.agent_select and self.agent_select._is_safe_to_interact():
                    self.agent_select.set_value(self.agent_id)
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

            # When the store pushes an update (job_state is set), force an immediate redraw
            force = job_state is not None or len(args) > 0 or kwargs.get("force", False)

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

    def _take_definition(self, kind: str, text: str) -> None:
        """An agent, task or skill file from an answer into its inspector."""
        if kind == "skill":
            bus.emit("open_inspector", {"mode": "skill_config", "skill_id": name_of(text), "content": text})
        elif kind == "task":
            bus.emit("open_inspector", {"mode": "task_config", "task_id": definition_slug(name_of(text)), "content": text})
        else:
            bus.emit("open_inspector", {"mode": "agent_config", "agent_id": definition_slug(name_of(text)), "content": text})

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

    def _scroll_to_bottom(self) -> None:
        if self._feed_container and self._feed_container._is_safe_to_interact():
            self._feed_container.run_method(
                "scrollTo", {"top": 999999, "behavior": "instant"}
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
                "Cannot clear session while a job is running in it.", color="warning"
            )
            return

        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[380px]"):
            ui.label(f"Clear the history of '{self.session_id}'?").classes("text-sm font-bold")
            ui.label(
                "The agents' messages in this session are removed; files in its "
                "work folder stay."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Clear", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return

        _, err = await self.api_client.sessions.clear_history(self.session_id)
        if err:
            ui.notify(f"⚠️ Error resetting session: {err}", color="negative")
            return

        self.messages.clear()
        self.file_staging.clear()
        self._update_ui_state()

        ui.notify("Session history reset.", color="positive")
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
            self.agent_select.options = agents
            if self.agent_id not in agents and len(agents) > 0:
                self.agent_id = agents[0]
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
            if not sessions:
                sessions = [self.session_id]

            self.session_select.options = sessions
            if self.session_id not in sessions and len(sessions) > 0:
                self.session_id = sessions[0]
                self.session_select.value = self.session_id
            else:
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

    def _render_messages(self) -> None:
        if not self.chat_container or not self.chat_container._is_safe_to_interact():
            return

        with self.chat_container:
            self.chat_container.clear()

            # A running turn saves its steps as they happen; while its job is
            # shown live below, the saved copy would show them twice
            # (also while a stopped job's live area waits for its closed turn)
            active_job = self.job_store.get_active_job_for_session(self.session_id)
            job_is_live = (
                active_job is not None and active_job.status == "running"
            ) or self._live_job_id is not None

            # Render DB history (past turns, and running ones of other processes)
            for msg in self.messages:
                role = msg.get("role")
                is_user = role == "user"
                status = msg.get("status") or "completed"
                if status == "running" and job_is_live:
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
                                "text-sm text-slate-800 break-words whitespace-pre-wrap"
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
                                found = extract_definition(content)
                                if found:
                                    kind, text = found
                                    ui.button(
                                        f"{kind.title()} inspector", icon="east",
                                        on_click=lambda k=kind, t=text: self._take_definition(k, t),
                                    ).props("dense flat no-caps color=primary").classes("self-end").tooltip(
                                        f"Open this {'SKILL.md' if kind == 'skill' else kind + ' file'} in the "
                                        f"{kind} inspector (replaces its content; nothing is saved until you click Save)"
                                    )

                        if telemetry and status == "completed" and "phases" in telemetry:
                            # Unfinished turns only carry their job's ids
                            render_extended_telemetry(telemetry)

        self._scroll_to_bottom()

    def _reset_live_job(self) -> None:
        """Cleanly discards the live area (job finished/cancelled/session switched)."""
        if self.live_stream_container and self.live_stream_container._is_safe_to_interact():
            with self.live_stream_container:
                self.live_stream_container.clear()
        self._live_job_id = None
        self._live_steps_container = None
        self._live_rendered_steps = []
        self._live_final_md = None
        self._live_final_text = None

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
                    self._live_steps_container = ui.column().classes(
                        "w-full min-w-0 items-stretch gap-2 p-0 m-0 overflow-x-hidden"
                    )
            self._live_job_id = active_job.job_id
            self._live_rendered_steps = []
            self._live_final_md = None
            self._live_final_text = None

        if self._live_steps_container is None:
            return

        steps = active_job.steps

        with self.live_stream_container:
            # Append new steps and collapse the previous ones, exactly like
            # the old stream_renderer.py logic.
            while len(self._live_rendered_steps) < len(steps):
                idx = len(self._live_rendered_steps)
                step_data = steps[idx]

                for entry in self._live_rendered_steps:
                    exp = entry.get("exp")
                    if exp and hasattr(exp, "value"):
                        exp.value = False

                # render_message_step only knows "thinking"/"thought" and the
                # tool variants. Running thinking steps arrive from the backend
                # as "thinking_live" — without normalisation they would hit the
                # (None, None) fallback and not be rendered at all.
                raw_type = str(step_data.get("type", "thinking")).lower()
                if raw_type == "approval":
                    with self._live_steps_container:
                        card = ApprovalCard(step_data, self._decide_approval)
                    self._live_rendered_steps.append(
                        {"exp": None, "md": None, "type": raw_type, "last_text": None, "card": card}
                    )
                    continue
                normalized_step = step_data
                if raw_type == "thinking_live":
                    normalized_step = dict(step_data)
                    normalized_step["type"] = "thinking"

                with self._live_steps_container:
                    exp, md = render_message_step(normalized_step, is_active=True)

                self._live_rendered_steps.append(
                    {
                        "exp": exp,
                        "md": md,
                        "type": raw_type,
                        "last_text": None,
                    }
                )

            # Update the content of existing steps live (instead of creating
            # them again) — this is what makes streaming visible.
            for idx, step_data in enumerate(steps):
                if idx >= len(self._live_rendered_steps):
                    continue
                entry = self._live_rendered_steps[idx]
                if entry.get("card") is not None:
                    entry["card"].update(step_data)
                    continue
                md_elem = entry.get("md")
                if not md_elem:
                    continue

                if "tool" in entry["type"]:
                    result_text = step_data.get("result")
                    text = f"```json\n{result_text}\n```" if result_text else None
                else:
                    text = step_data.get("content") or step_data.get("thought") or ""

                if text and text != entry.get("last_text"):
                    md_elem.set_content(text)
                    entry["last_text"] = text

            # Final answer: create the card once, afterwards only update the text.
            if active_job.final_answer:
                if self._live_final_md is None:
                    for entry in self._live_rendered_steps:
                        exp = entry.get("exp")
                        if exp and hasattr(exp, "value"):
                            exp.value = False

                    with self._live_steps_container:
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
                                ui.label("FINAL ANSWER").classes(
                                    "font-bold text-xs uppercase text-sky-900 tracking-wider"
                                )
                            self._live_final_md = ui.markdown(
                                active_job.final_answer
                            ).classes(
                                "w-full min-w-0 text-sm leading-relaxed "
                                "text-slate-800 break-words whitespace-pre-wrap overflow-wrap-anywhere"
                            )
                    self._live_final_text = active_job.final_answer
                elif active_job.final_answer != self._live_final_text:
                    self._live_final_md.set_content(active_job.final_answer)
                    self._live_final_text = active_job.final_answer

        self._scroll_to_bottom()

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

    def is_running(self) -> bool:
        active_job = self.job_store.get_active_job_for_session(self.session_id)
        return active_job is not None and active_job.status == "running"

    async def run_task(
        self, task_id: str, inputs: dict[str, Any], label: str, agent_id: str | None = None
    ) -> None:
        """Runs a task like a flow step (its prompt, inputs and answer
        format) in this chat's session; `label` stands for the prompt until
        the history shows the rendered one."""
        if self.is_running():
            ui.notify("A job is running in this session.", color="warning")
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

    async def _on_session_changed(self, e: Any) -> None:
        new_session = e.value if hasattr(e, "value") else e
        if not new_session or new_session == self.session_id:
            return

        self.session_id = str(new_session)
        self.file_staging.clear()
        if self.on_session_change:
            self.on_session_change(self.session_id)

        await self.fetch_remote_history()
        self._update_ui_state()
        await self._follow_running_job()

    def _on_agent_changed(self, e: Any) -> None:
        val = e.value if hasattr(e, "value") else e
        if val:
            self.agent_id = str(val)

    async def _create_new_session(self) -> None:
        new_session_id = f"session-{str(uuid.uuid4())[:8]}"

        options = list(self.session_select.options) if self.session_select else []
        if new_session_id not in options:
            options.append(new_session_id)

        if self.session_select and self.session_select._is_safe_to_interact():
            self.session_select.options = options
            self.session_select.value = new_session_id

        await self._on_session_changed(new_session_id)

    def render(self) -> None:
        self._client = ui.context.client
        if not self._subscribed:
            self.job_store.subscribe(self._poll_store_state)
            bus.on(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = True
            self._client.on_delete(self.dispose)

        # Polling timer so live events are rendered smoothly on the main thread
        ui.timer(0.1, self._poll_store_state)
        # Jobs started elsewhere in this session (flow steps)
        ui.timer(2.0, self._follow_running_job)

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
                        on_change=self._on_session_changed,
                    )
                    .props("dense options-dense outlined bg-white")
                    .classes("flex-[1.5] min-w-[180px]")
                )

                with self.session_select.add_slot("append"):
                    self.reset_button = delete_button(
                        None, "Clear session history"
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
                # Shift+Enter starts a new line
                self.input_field = (
                    ui.textarea(placeholder="Type message or attach files...")
                    .props("borderless dense autogrow rows=1")
                    .classes("flex-grow px-2 max-h-60 overflow-y-auto")
                )
                self.input_field.on("keydown.enter.exact.prevent", self.submit_prompt)
                if self.input_addon:
                    self.input_addon()

                self.send_button = ui.button(
                    icon="send", on_click=self.submit_prompt
                ).props("round flat color=primary")