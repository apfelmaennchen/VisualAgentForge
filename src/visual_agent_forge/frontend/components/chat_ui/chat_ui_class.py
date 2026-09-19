import asyncio
import uuid
from typing import Any

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import (
    BackendApiClient,
)
from visual_agent_forge.frontend.components.chat_ui.file_staging import FileStaging
from visual_agent_forge.frontend.components.chat_ui.render_message_step import (
    render_message_step,
)
from visual_agent_forge.frontend.components.chat_ui.render_telemetry import (
    render_extended_telemetry,
)
from visual_agent_forge.frontend.components.chat_ui.stream_renderer import (
    StreamRenderer,
)
from visual_agent_forge.frontend.components.event_bus import bus


class ChatUI:
    """NiceGUI Execution Feed component for interacting with the Visual Agent Forge backend."""

    def __init__(
        self,
        api_client: BackendApiClient,
        app_instance: Any = None,
        agent_id: str = "default_agent",
        session_id: str = "default_session",
        project_id: str = "default_project",
    ):
        self.api_client: BackendApiClient = api_client
        self.app = app_instance
        self.agent_id = agent_id
        self.session_id = session_id
        self.project_id = project_id

        self.messages: list[dict[str, Any]] = []
        self.is_generating: bool = False
        self.active_job_id: str | None = None

        # Helper Components
        self.file_staging = FileStaging(self.api_client)
        self.stream_renderer = StreamRenderer(self.api_client)

        # Client / Task Management
        self._client: Client | None = None
        self._stream_task: asyncio.Task | None = None

        # UI Element References
        self.chat_container: ui.column | None = None
        self.live_stream_container: ui.column | None = None
        self.input_field: ui.input | None = None
        self.send_button: ui.button | None = None
        self.reset_button: ui.button | None = None
        self.btn_stop: ui.button | None = None

        self.project_select: ui.select | None = None
        self.agent_select: ui.select | None = None
        self.session_select: ui.select | None = None
        self.new_session_button: ui.button | None = None
        self.edit_agent_button: ui.button | None = None

    # --- LIFECYCLE MANAGEMENT ---

    async def initialize(self) -> None:
        """Explicit async initialization. Should be called after render()."""
        await self.refresh_all()

    # --- EVENT BUS EMITTERS ---

    def _emit_inspector_event(
        self, mode: str, payload: dict[str, Any] | None = None
    ) -> None:
        event_data = {
            "mode": mode,
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "project_id": self.project_id,
        }
        if payload and isinstance(payload, dict):
            event_data.update(payload)

        bus.emit("open_inspector", event_data)

    def _emit_edit_agent(self) -> None:
        self._emit_inspector_event(mode="agent_config")

    # --- HELPER / SAFETY METHODS ---

    def _cancel_active_stream(self) -> None:
        """Safely cancels running stream background task if alive."""
        if self._stream_task and not self._stream_task.done():
            self._stream_task.cancel()
            self._stream_task = None
        self.active_job_id = None
        self.is_generating = False
        self._set_inputs_enabled(True)

    def _scroll_to_bottom(self) -> None:
        """Executes instant scroll to bottom on feed container without layout thrashing."""
        if self.chat_container:
            self.chat_container.run_method(
                "scrollTo", {"top": 999999, "behavior": "instant"}
            )

    # --- WORKBENCH ACTIONS ---

    async def stop_execution(self) -> None:
        """Cancels active job execution on the backend and stops stream listener."""
        if not self.active_job_id:
            return

        job_to_cancel = self.active_job_id
        self._cancel_active_stream()

        _, err = await self.api_client.jobs.cancel(job_to_cancel)
        if err:
            ui.notify(f"⚠️ Error cancelling job: {err}", color="warning")
        else:
            ui.notify("Job execution cancelled.", color="info")

        self._set_inputs_enabled(True)
        await self.fetch_remote_history()
        self._render_messages()

    async def clear_session(self) -> None:
        """Clears current chat history for the active session."""
        if self.is_generating:
            ui.notify(
                "Please wait until response generation finishes.", color="warning"
            )
            return

        self._cancel_active_stream()

        _, err = await self.api_client.sessions.clear_history(self.session_id)
        if err:
            ui.notify(f"⚠️ Error resetting session: {err}", color="negative")
            return

        self.messages.clear()
        self.file_staging.clear()
        if self.live_stream_container:
            self.live_stream_container.clear()
        self._render_messages()

        ui.notify("Session history reset.", color="positive")
        await self.fetch_available_sessions()

    async def refresh_all(self) -> None:
        """Refreshes available agents, active sessions, history, and active jobs."""
        self._cancel_active_stream()
        await self.fetch_available_agents()
        await self.fetch_available_sessions()
        await self.fetch_remote_history()
        self._render_messages()
        await self._check_and_attach_active_job()
        ui.notify("Workspace reloaded.", color="info")

    async def fetch_available_agents(self) -> None:
        """Fetches list of available agents."""
        agents, err = await self.api_client.agents.fetch_available()
        if err:
            ui.notify(f"⚠️ Agents error: {err}", color="warning")
            return

        if agents and self.agent_select:
            self.agent_select.options = agents
            if self.agent_id not in agents and len(agents) > 0:
                self.agent_id = agents[0]
                self.agent_select.value = self.agent_id
            else:
                self.agent_select.update()

    async def fetch_available_sessions(self) -> None:
        """Fetches list of active sessions."""
        sessions, err = await self.api_client.sessions.fetch_available()
        if err:
            ui.notify(f"⚠️ Session error: {err}", color="warning")
            return

        if self.session_select:
            if not sessions:
                sessions = [self.session_id]

            self.session_select.options = sessions
            if self.session_id not in sessions and len(sessions) > 0:
                self.session_id = sessions[0]
                self.session_select.value = self.session_id
            else:
                self.session_select.update()

    async def fetch_remote_history(self, max_turns: int = 10) -> None:
        """Fetches history for active session from backend and updates local model."""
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
                    }
                )

    async def _check_and_attach_active_job(self) -> None:
        """Checks once on session switch/startup if an active job is already running."""
        if self.active_job_id:
            return

        jobs, err = await self.api_client.sessions.fetch_jobs(
            session_id=self.session_id,
            status="started",
        )

        if err:
            ui.notify(f"Could not check active jobs: {err}", color="error")
            return

        if not jobs:
            return

        active_job = jobs[0]
        job_id = active_job.get("id")
        if job_id:
            self.active_job_id = job_id
            self.is_generating = True

            if self._client:
                with self._client:
                    self._set_inputs_enabled(False)

            self._stream_task = asyncio.create_task(
                self._attach_and_stream_job(job_id)
            )

    async def _attach_and_stream_job(self, job_id: str) -> None:
        """Mounts job UI into live stream container and streams backend SSE events."""
        if not self.live_stream_container or not self._client:
            ui.notify(
                "Cannot attach stream: Live stream container or client context missing.",
                color="warning",
            )
            self.is_generating = False
            self.active_job_id = None
            self._set_inputs_enabled(True)
            return

        try:
            with self._client:
                with self.live_stream_container:
                    self.live_stream_container.clear()
                    rendered_steps: list[tuple[Any | None, Any | None, str]] = []

                    with ui.column().classes(
                        "w-full min-w-0 items-stretch gap-2 my-2 border-l-2 "
                        "border-sky-400 pl-3 py-1 overflow-x-hidden"
                    ):
                        ui.label(f"AGENT ({self.agent_id}) — EXECUTING...").classes(
                            "text-[10px] font-bold text-sky-600 tracking-wider"
                        )
                        live_container = ui.column().classes(
                            "w-full min-w-0 items-stretch gap-2 p-0 m-0 overflow-x-hidden"
                        )

                await asyncio.sleep(0.01)
                await self.stream_renderer.stream_and_render(
                    job_id=job_id,
                    live_container=live_container,
                    rendered_steps=rendered_steps,
                    client=self._client,
                    is_active_check=lambda: self.active_job_id == job_id,
                    scroll_to_bottom=self._scroll_to_bottom,
                )
        except Exception as err:
            ui.notify(f"Error setting up job stream UI: {err}", color="error")
        finally:
            self.active_job_id = None
            self.is_generating = False
            self._set_inputs_enabled(True)

            if self._client:
                with self._client:
                    if self.live_stream_container:
                        self.live_stream_container.clear()

                    try:
                        await self.fetch_remote_history()
                        self._render_messages()
                    except Exception:
                        ui.notify(
                            "Failed to refresh history after stream end",
                            color="error",
                        )
                        self._render_messages()

    async def _start_job(self, prompt: str) -> str | None:
        """Starts a generation job via backend client."""
        job_id, err = await self.api_client.jobs.start(
            agent_id=self.agent_id,
            session_id=self.session_id,
            prompt=prompt,
        )
        if err:
            ui.notify(f"Cannot start job: {err}", color="negative")
            return None
        return job_id

    def _set_inputs_enabled(self, enabled: bool) -> None:
        """Toggles active status of interactive inputs and control buttons."""
        if self.input_field:
            self.input_field.set_enabled(enabled)
        if self.send_button:
            self.send_button.set_enabled(enabled)
        if self.reset_button:
            self.reset_button.set_enabled(enabled)
        if self.project_select:
            self.project_select.set_enabled(enabled)
        if self.agent_select:
            self.agent_select.set_enabled(enabled)
        if self.session_select:
            self.session_select.set_enabled(enabled)
        if self.new_session_button:
            self.new_session_button.set_enabled(enabled)
        if self.edit_agent_button:
            self.edit_agent_button.set_enabled(enabled)
        if self.btn_stop:
            self.btn_stop.set_enabled(not enabled)

    def _render_messages(self) -> None:
        """Renders workbench execution feed history into chat_container."""
        if not self.chat_container:
            return

        with self.chat_container:
            self.chat_container.clear()
            for msg in self.messages:
                role = msg.get("role")
                is_user = role == "user"

                if is_user:
                    with ui.row().classes("w-full justify-end my-1"):
                        with ui.column().classes(
                            "max-w-[85%] bg-white border border-slate-200 "
                            "rounded-lg p-3 shadow-xs gap-1 break-words overflow-hidden"
                        ):
                            ui.label("USER").classes(
                                "text-[10px] font-bold text-slate-400 tracking-wider"
                            )
                            ui.markdown(msg.get("content", "")).classes(
                                "text-sm text-slate-800 break-words whitespace-pre-wrap"
                            )
                else:
                    with ui.column().classes(
                        "w-full min-w-0 items-stretch gap-2 my-2 border-l-2 "
                        "border-slate-300 pl-3 py-1 overflow-x-hidden"
                    ):
                        ui.label(f"AGENT ({self.agent_id})").classes(
                            "text-[10px] font-bold text-slate-400 tracking-wider"
                        )

                        turn_sequence = msg.get("turn_sequence", [])
                        if turn_sequence:
                            for step in turn_sequence:
                                render_message_step(step, is_active=False)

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
                                    ui.label("FINAL ANSWER").classes(
                                        "font-bold text-xs uppercase text-sky-900 tracking-wider"
                                    )
                                ui.markdown(content).classes(
                                    "w-full min-w-0 text-sm leading-relaxed "
                                    "text-slate-800 break-words whitespace-pre-wrap overflow-wrap-anywhere"
                                )

                        if msg.get("telemetry"):
                            render_extended_telemetry(msg["telemetry"])

    async def submit_prompt(self) -> None:
        """Processes outgoing user message and initiates streaming UI."""
        if self.is_generating or self.active_job_id or not self.input_field:
            return

        user_text = self.input_field.value
        if not user_text and not self.file_staging.staged_files:
            return

        self._cancel_active_stream()

        self.is_generating = True
        self._set_inputs_enabled(False)

        user_text_cache = self.input_field.value
        self.input_field.value = ""

        full_payload = self.file_staging.prepare_user_payload(
            user_text_cache, self.session_id
        )

        user_msg = {"role": "user", "content": full_payload}
        self.messages.append(user_msg)
        self._render_messages()

        job_id = await self._start_job(full_payload)
        if job_id:
            self.active_job_id = job_id
            self._stream_task = asyncio.create_task(
                self._attach_and_stream_job(job_id)
            )
        else:
            if user_msg in self.messages:
                self.messages.remove(user_msg)
            self._render_messages()
            self.is_generating = False
            self.active_job_id = None
            self._set_inputs_enabled(True)

    async def _on_session_changed(self, e: Any) -> None:
        """Handles session selection change."""
        new_session = e.value if hasattr(e, "value") else e
        if not new_session or new_session == self.session_id:
            return

        self._cancel_active_stream()
        self.session_id = str(new_session)
        self.file_staging.clear()
        await self.fetch_remote_history()
        self._render_messages()
        await self._check_and_attach_active_job()

    def _on_agent_changed(self, e: Any) -> None:
        """Handles agent selection change."""
        val = e.value if hasattr(e, "value") else e
        if val:
            self.agent_id = str(val)

    def _on_project_changed(self, e: Any) -> None:
        """Handles project selection change."""
        val = e.value if hasattr(e, "value") else e
        if val:
            self.project_id = str(val)

    async def _create_new_session(self) -> None:
        """Generates a new session ID, selects it, and initializes fresh state."""
        if self.is_generating:
            return

        new_session_id = f"session-{str(uuid.uuid4())[:8]}"

        options = list(self.session_select.options) if self.session_select else []
        if new_session_id not in options:
            options.append(new_session_id)

        if self.session_select:
            self.session_select.options = options
            self.session_select.value = new_session_id

        # Explicitly trigger context update for the newly generated session
        await self._on_session_changed(new_session_id)

    def render(self) -> None:
        """Renders main interface layout with unified flex header controls."""
        self._client = ui.context.client

        with ui.column().classes("w-full h-full p-0 gap-1.5 flex-col items-stretch"):
            # --- TOP CONTROL BAR ---
            with ui.row().classes(
                "w-full items-center bg-slate-100 p-2 rounded-lg "
                "border border-slate-200 gap-2 shadow-xs flex-none flex-nowrap"
            ):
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
                    self.reset_button = (
                        ui.button(
                            icon="delete_sweep",
                            on_click=self.clear_session,
                        )
                        .props("flat round dense color=red size=sm")
                        .tooltip("Clear session history")
                    )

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
                    .classes("flex-1 min-w-[130px]")
                )

                with self.agent_select.add_slot("append"):
                    self.edit_agent_button = (
                        ui.button(
                            icon="edit",
                        )
                        .props("flat round dense color=primary size=sm")
                        .tooltip("Edit agent configuration")
                        .on("click.stop", self._emit_edit_agent)
                    )

                # MEDIA PLAYER CONTROL BOX
                with ui.row().classes(
                    "items-center gap-0.5 bg-white border border-slate-300 rounded-md p-1 shadow-xs ml-auto flex-none"
                ):
                    # STOP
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
                ).props("flat round dense color=grey-7").tooltip("Reload workspace").classes("flex-none")

            # --- EXECUTION FEED CONTAINER ---
            with ui.column().classes(
                "w-full h-[calc(100vh-200px)] overflow-y-auto p-3 bg-slate-50 "
                "border border-slate-200 rounded-lg gap-3 items-stretch"
            ):
                self.chat_container = ui.column().classes(
                    "w-full gap-3 items-stretch p-0 m-0"
                )
                self.live_stream_container = ui.column().classes(
                    "w-full gap-3 items-stretch p-0 m-0"
                )

            # --- FILE CHIPS CONTAINER ---
            file_container = ui.row().classes(
                "w-full gap-2 items-center empty:hidden"
            )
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

                self.input_field = (
                    ui.input(placeholder="Type message or attach files...")
                    .props("borderless dense")
                    .classes("flex-grow px-2")
                )
                self.input_field.on("keydown.enter", self.submit_prompt)

                self.send_button = ui.button(
                    icon="send", on_click=self.submit_prompt
                ).props("round flat color=primary")