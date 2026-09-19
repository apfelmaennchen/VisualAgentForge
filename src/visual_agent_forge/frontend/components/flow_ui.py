import asyncio
import uuid
from typing import Any

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import (
    BackendApiClient,
)
from visual_agent_forge.frontend.components.chat_ui.stream_renderer import (
    StreamRenderer,
)
from visual_agent_forge.frontend.components.event_bus import bus


class FlowUI:
    """NiceGUI Execution Feed component for managing and running Agent Flows in Visual Agent Forge."""

    def __init__(
        self,
        api_client: BackendApiClient,
        app_instance: Any = None,
        flow_id: str = "default_flow",
        session_id: str = "default_session",
        project_id: str = "default_project",
    ):
        self.api_client: BackendApiClient = api_client
        self.app = app_instance
        self.flow_id = flow_id
        self.session_id = session_id
        self.project_id = project_id

        # Flow Payload & Steps
        self.flow_name: str = "New Agent Flow"
        self.flow_description: str = ""
        self.initial_inputs: dict[str, Any] = {"topic": "AI Market Trends"}
        self.steps: list[dict[str, Any]] = []

        # Flow Execution & State
        self.flow_status: str = "idle"  # idle | running | paused | completed | error
        self.selected_step_id: str | None = None
        self.step_states: dict[str, str] = {}
        self.step_results: dict[str, Any] = {}

        self.is_generating: bool = False
        self.active_job_id: str | None = None

        # Helper Components
        self.stream_renderer = StreamRenderer(self.api_client)

        # Client / Task Management
        self._client: Client | None = None
        self._stream_task: asyncio.Task | None = None

        # UI Element References
        self.feed_container: ui.column | None = None
        self.live_stream_container: ui.column | None = None
        self.steps_container: ui.column | None = None

        # Select Controls
        self.project_select: ui.select | None = None
        self.session_select: ui.select | None = None
        self.flow_select: ui.select | None = None

        self.new_session_button: ui.button | None = None
        self.edit_flow_button: ui.button | None = None
        self.reset_session_button: ui.button | None = None
        self.refresh_button: ui.button | None = None

        # Media Player Controls
        self.btn_rewind: ui.button | None = None
        self.btn_play_pause: ui.button | None = None
        self.btn_stop: ui.button | None = None

        self.status_label: ui.label | None = None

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
            "flow_id": self.flow_id,
            "session_id": self.session_id,
            "project_id": self.project_id,
        }
        if payload and isinstance(payload, dict):
            event_data.update(payload)

        bus.emit("open_inspector", event_data)

    def _emit_edit_flow(self) -> None:
        self._emit_inspector_event(mode="flow_config")

    def _emit_select_step(self, step: dict[str, Any]) -> None:
        self.selected_step_id = step.get("id")
        self._render_steps()
        self._emit_inspector_event(mode="step_config", payload={"step": step})

    # --- HELPER / SAFETY METHODS ---

    def _cancel_active_stream(self) -> None:
        """Safely cancels running stream background task if alive."""
        if self._stream_task and not self._stream_task.done():
            self._stream_task.cancel()
            self._stream_task = None
        self.active_job_id = None
        self.is_generating = False
        self._update_status("idle")
        self._update_control_states()

    def _scroll_to_bottom(self) -> None:
        """Executes instant scroll to bottom on feed container without layout thrashing."""
        if self.feed_container:
            self.feed_container.run_method(
                "scrollTo", {"top": 999999, "behavior": "instant"}
            )

    def _update_status(self, new_status: str) -> None:
        self.flow_status = new_status
        if self.status_label:
            self.status_label.set_text(f"Status: {self.flow_status.upper()}")

    def _update_control_states(self) -> None:
        """Updates interactive state and icon toggle for controls based on generation state."""
        enabled = not self.is_generating

        if self.project_select:
            self.project_select.set_enabled(enabled)
        if self.session_select:
            self.session_select.set_enabled(enabled)
        if self.flow_select:
            self.flow_select.set_enabled(enabled)
        if self.new_session_button:
            self.new_session_button.set_enabled(enabled)
        if self.edit_flow_button:
            self.edit_flow_button.set_enabled(enabled)
        if self.reset_session_button:
            self.reset_session_button.set_enabled(enabled)

        # Media Player Button States
        if self.btn_rewind:
            self.btn_rewind.set_enabled(enabled)

        if self.btn_stop:
            self.btn_stop.set_enabled(self.is_generating)

        if self.btn_play_pause:
            # Toggle Icon and Color depending on execution status
            if self.is_generating:
                self.btn_play_pause.props("icon=pause color=amber-8")
                self.btn_play_pause.tooltip("Pause Execution")
            else:
                self.btn_play_pause.props("icon=play_arrow color=positive")
                self.btn_play_pause.tooltip("Execute Flow (Play)")

    # --- WORKBENCH ACTIONS ---

    async def toggle_play_pause(self) -> None:
        """Toggles execution between start and pause."""
        if self.is_generating:
            await self.pause_flow_execution()
        else:
            await self.start_flow_execution()

    async def clear_session(self) -> None:
        """Clears current history and step results for the active session (Rewind action)."""
        if self.is_generating:
            ui.notify(
                "Please stop flow execution before resetting.", color="warning"
            )
            return

        self._cancel_active_stream()

        _, err = await self.api_client.sessions.clear_history(self.session_id)
        if err:
            ui.notify(f"⚠️ Error resetting session: {err}", color="negative")
            return

        self.step_results.clear()
        self.step_states = {s["id"]: "pending" for s in self.steps if "id" in s}
        if self.live_stream_container:
            self.live_stream_container.clear()
        self._render_steps()

        ui.notify("Session history reset.", color="positive")
        await self.fetch_available_sessions()

    async def pause_flow_execution(self) -> None:
        """Pausiert den Flow."""
        if not self.is_generating:
            return
        ui.notify("Pause event triggered.", color="info")
        self._update_status("paused")
        self._update_control_states()

    async def stop_flow_execution(self) -> None:
        """Stoppt die Ausführung und bricht den Stream ab."""
        if not self.is_generating:
            return
        self._cancel_active_stream()
        ui.notify("Flow execution stopped.", color="warning")

    async def refresh_all(self) -> None:
        """Refreshes available flows, active sessions, history, and active jobs."""
        self._cancel_active_stream()
        #await self.fetch_available_flows()
        await self.fetch_available_sessions()
        #await self.fetch_flow_definition()
        self._render_steps()
        await self._check_and_attach_active_job()
        ui.notify("Workspace reloaded.", color="info")

    async def fetch_available_flows(self) -> None:
        """Fetches list of available flows."""
        flows, err = await self.api_client.flows.fetch_available()
        if err:
            ui.notify(f"⚠️ Flows error: {err}", color="warning")
            return

        if flows and self.flow_select:
            self.flow_select.options = flows
            if self.flow_id not in flows and len(flows) > 0:
                self.flow_id = flows[0]
                self.flow_select.value = self.flow_id
            else:
                self.flow_select.update()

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

    async def fetch_flow_definition(self) -> None:
        """Fetches flow configuration and step stack from backend."""
        flow_data, err = await self.api_client.flows.get_flow(self.flow_id)
        if err or not flow_data:
            return

        self.flow_name = flow_data.get("name", self.flow_id)
        self.flow_description = flow_data.get("description", "")
        self.initial_inputs = flow_data.get("initial_inputs", {})
        self.steps = flow_data.get("steps", [])
        self.step_states = {s["id"]: "pending" for s in self.steps if "id" in s}

    async def _check_and_attach_active_job(self) -> None:
        """Checks on session switch or startup if an active flow job is running."""
        if self.active_job_id:
            return

        jobs, err = await self.api_client.sessions.fetch_jobs(
            session_id=self.session_id,
            status="started",
        )

        if err or not jobs:
            return

        active_job = jobs[0]
        job_id = active_job.get("id")
        if job_id:
            self.active_job_id = job_id
            self.is_generating = True
            self._update_status("running")
            self._update_control_states()
            self._stream_task = asyncio.create_task(
                self._attach_and_stream_job(job_id)
            )

    async def _attach_and_stream_job(self, job_id: str) -> None:
        """Mounts execution UI into live stream container and streams SSE events."""
        if not self.live_stream_container or not self._client:
            ui.notify(
                "Cannot attach stream: Live stream container missing.",
                color="warning",
            )
            self.is_generating = False
            self.active_job_id = None
            self._update_status("idle")
            self._update_control_states()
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
                        ui.label(f"FLOW ({self.flow_id}) — EXECUTING...").classes(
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
            self._update_status("completed")
        except Exception as err:
            self._update_status("error")
            ui.notify(f"Error executing flow stream: {err}", color="error")
        finally:
            self.active_job_id = None
            self.is_generating = False
            self._update_control_states()

            if self._client:
                with self._client:
                    if self.live_stream_container:
                        self.live_stream_container.clear()
                    self._render_steps()

    async def start_flow_execution(self) -> None:
        """Starts flow execution job via backend client."""
        if self.is_generating or self.active_job_id:
            return

        self._cancel_active_stream()

        self.is_generating = True
        self._update_status("running")
        self._update_control_states()

        job_id, err = await self.api_client.jobs.start_flow(
            flow_id=self.flow_id,
            session_id=self.session_id,
            inputs=self.initial_inputs,
        )

        if job_id:
            self.active_job_id = job_id
            self._stream_task = asyncio.create_task(
                self._attach_and_stream_job(job_id)
            )
        else:
            ui.notify(f"Failed to start flow job: {err}", color="negative")
            self.is_generating = False
            self._update_status("error")
            self.active_job_id = None
            self._update_control_states()

    # --- EVENT HANDLERS ---

    async def _on_session_changed(self, e: Any) -> None:
        new_session = e.value if hasattr(e, "value") else e
        if not new_session or new_session == self.session_id:
            return

        self._cancel_active_stream()
        self.session_id = str(new_session)
        self._render_steps()
        await self._check_and_attach_active_job()

    async def _on_flow_changed(self, e: Any) -> None:
        val = e.value if hasattr(e, "value") else e
        if val:
            self.flow_id = str(val)
            await self.fetch_flow_definition()
            self._render_steps()

    def _on_project_changed(self, e: Any) -> None:
        val = e.value if hasattr(e, "value") else e
        if val:
            self.project_id = str(val)

    async def _create_new_session(self) -> None:
        if self.is_generating:
            return

        new_session_id = f"session-{str(uuid.uuid4())[:8]}"

        options = list(self.session_select.options) if self.session_select else []
        if new_session_id not in options:
            options.append(new_session_id)
            if self.session_select:
                self.session_select.options = options
                self.session_select.value = new_session_id

    # --- RENDERING METHODS ---

    def _render_steps(self) -> None:
        """Renders collapsible flow structures and step components into feed_container."""
        if not self.steps_container:
            return

        with self.steps_container:
            self.steps_container.clear()

            # 1. Flow Configuration Expander
            with ui.expansion(
                "FLOW CONFIGURATION", icon="settings"
            ).classes(
                "w-full border border-slate-200 rounded-lg bg-slate-50/50 "
                "text-xs font-bold text-slate-700 shadow-xs"
            ):
                with ui.column().classes("w-full p-3 gap-3 font-normal text-xs bg-white border-t border-slate-200"):
                    ui.input(
                        label="Flow Name",
                        value=self.flow_name,
                        on_change=lambda e: setattr(self, "flow_name", e.value),
                    ).classes("w-full dense text-xs").props("outlined")

                    ui.textarea(
                        label="Description",
                        value=self.flow_description,
                        on_change=lambda e: setattr(self, "flow_description", e.value),
                    ).classes("w-full dense text-xs").props("outlined rows=2")

            # 2. Initial Execution Inputs Expander
            with ui.expansion("INITIAL INPUTS", icon="tune").classes(
                "w-full border border-slate-200 rounded-lg bg-slate-50/50 "
                "text-xs font-bold text-slate-700 shadow-xs"
            ):
                with ui.column().classes("w-full p-3 gap-3 font-normal text-xs bg-white border-t border-slate-200"):
                    with ui.row().classes("w-full items-center justify-between pb-1"):
                        ui.label("Global parameters passed into starting execution context:").classes(
                            "text-xs text-slate-500 italic"
                        )
                        ui.button(
                            "Add Parameter",
                            icon="add",
                            on_click=self._add_initial_input_field,
                        ).props("flat dense size=sm color=primary")

                    if not self.initial_inputs:
                        ui.label("No initial inputs defined.").classes("text-xs text-slate-400 italic")
                    else:
                        for key, val in list(self.initial_inputs.items()):
                            with ui.row().classes("w-full items-center gap-2"):
                                k_in = ui.input(value=key).classes("w-1/3 dense text-xs").props("outlined")
                                v_in = ui.input(value=str(val)).classes("flex-1 dense text-xs").props("outlined")

                                def update_k(e, old_k=key):
                                    nk = e.value.strip()
                                    if nk and nk != old_k:
                                        self.initial_inputs[nk] = self.initial_inputs.pop(old_k)

                                def update_v(e, k=key):
                                    self.initial_inputs[k] = e.value

                                k_in.on("blur", update_k)
                                v_in.on("change", update_v)

                                ui.button(
                                    icon="delete",
                                    on_click=lambda k=key: self._remove_initial_input(k),
                                ).props("flat round dense size=sm color=negative")

            # 3. Flow Steps Stack
            for idx, step in enumerate(self.steps):
                self._render_single_step_card(step, idx)

            # 4. End-of-Flow Empty Box for Adding Steps
            with ui.card().classes(
                "w-full p-4 border border-dashed border-slate-300 hover:border-primary "
                "items-center justify-center bg-white cursor-pointer transition-colors shadow-xs"
            ).on("click", lambda: self._insert_step(len(self.steps))):
                with ui.row().classes("items-center gap-2 text-slate-500 hover:text-primary"):
                    ui.icon("add_circle_outline").classes("text-xl")
                    ui.label("Add Step").classes("text-xs font-bold tracking-wider uppercase")

    def _render_single_step_card(self, step: dict[str, Any], index: int) -> None:
        step_id = step.get("id", f"step_{index + 1}")
        status = self.step_states.get(step_id, "pending")
        is_selected = self.selected_step_id == step_id

        border_styles = {
            "pending": "border-slate-200 bg-slate-50/50",
            "running": "border-sky-400 bg-sky-50/30 ring-1 ring-sky-300",
            "completed": "border-emerald-300 bg-emerald-50/20",
            "error": "border-rose-300 bg-rose-50/20",
        }

        selection_ring = "ring-2 ring-primary border-primary" if is_selected else ""

        step_exp = ui.expansion(
            f"STEP {index + 1}: {step_id.upper()}",
            icon="smart_toy",
            value=True,
        ).classes(
            f"w-full border rounded-lg shadow-xs font-bold text-xs text-slate-700 "
            f"{border_styles.get(status, 'border-slate-200')} {selection_ring}"
        )

        with step_exp:
            with ui.column().classes("w-full p-3 gap-3 font-normal text-xs bg-white border-t border-slate-200"):
                # Action Toolbar
                with ui.row().classes("w-full items-center justify-between pb-2 border-b border-slate-100"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label("Step ID:").classes("text-xs font-bold text-slate-400 uppercase tracking-wider")
                        id_input = ui.input(value=step_id).classes("dense font-bold text-xs w-48").props("outlined")
                        id_input.on("blur", lambda e, idx=index: self._update_step_id(idx, e.value))

                        if status == "running":
                            ui.spinner(size="xs", color="primary")

                    with ui.row().classes("items-center gap-1"):
                        ui.button(
                            icon="tune",
                            on_click=lambda s=step: self._emit_select_step(s),
                        ).props("flat round dense size=sm color=primary").tooltip("Inspect Step Config")

                        ui.button(
                            icon="arrow_upward",
                            on_click=lambda idx=index: self._move_step(idx, idx - 1),
                        ).props("flat round dense size=sm").tooltip("Move Up").set_enabled(index > 0)

                        ui.button(
                            icon="arrow_downward",
                            on_click=lambda idx=index: self._move_step(idx, idx + 1),
                        ).props("flat round dense size=sm").tooltip("Move Down").set_enabled(index < len(self.steps) - 1)

                        ui.button(
                            icon="add_circle_outline",
                            on_click=lambda idx=index: self._insert_step(idx + 1),
                        ).props("flat round dense size=sm color=primary").tooltip("Insert Step Below")

                        ui.button(
                            icon="delete",
                            on_click=lambda idx=index: self._delete_step(idx),
                        ).props("flat round dense size=sm color=negative").tooltip("Delete Step")

                # Core References
                with ui.row().classes("w-full gap-4 items-center"):
                    ui.input(
                        label="Agent ID",
                        value=step.get("agent_id", ""),
                        on_change=lambda e, s=step: s.update({"agent_id": e.value}),
                    ).classes("flex-1 dense text-xs").props("outlined icon=smart_toy")

                    ui.input(
                        label="Task ID",
                        value=step.get("task_id", ""),
                        on_change=lambda e, s=step: s.update({"task_id": e.value}),
                    ).classes("flex-1 dense text-xs").props("outlined icon=assignment")

                # Input Mapping Section
                with ui.expansion("INPUT MAPPING", icon="alt_route").classes(
                    "w-full text-xs text-slate-700 bg-slate-50/50 rounded-md border border-slate-200"
                ):
                    mapping = step.setdefault("input_mapping", {})
                    with ui.column().classes("w-full p-2 gap-2 bg-white border-t border-slate-200"):
                        for m_key, m_val in list(mapping.items()):
                            with ui.row().classes("w-full items-center gap-2"):
                                mk = ui.input(value=m_key).classes("w-1/3 dense text-xs").props("outlined")
                                mv = ui.input(value=str(m_val)).classes("flex-1 dense text-xs").props("outlined")

                                def update_mk(e, old_k=m_key, mp=mapping):
                                    nk = e.value.strip()
                                    if nk and nk != old_k:
                                        mp[nk] = mp.pop(old_k)

                                mk.on("blur", update_mk)
                                mv.on("change", lambda e, k=m_key, mp=mapping: mp.update({k: e.value}))

                                ui.button(
                                    icon="remove_circle_outline",
                                    on_click=lambda k=m_key, mp=mapping: (mp.pop(k), self._render_steps()),
                                ).props("flat round dense size=sm color=negative")

                        ui.button(
                            "Add Mapping Key",
                            icon="add",
                            on_click=lambda mp=mapping: (mp.update({f"param_{len(mp)+1}": ""}), self._render_steps()),
                        ).props("flat dense size=xs color=primary")

    # --- STEP HELPER OPERATIONS ---

    def _add_initial_input_field(self) -> None:
        new_key = f"input_{len(self.initial_inputs) + 1}"
        self.initial_inputs[new_key] = ""
        self._render_steps()

    def _remove_initial_input(self, key: str) -> None:
        self.initial_inputs.pop(key, None)
        self._render_steps()

    def _move_step(self, from_idx: int, to_idx: int) -> None:
        if 0 <= to_idx < len(self.steps):
            self.steps[from_idx], self.steps[to_idx] = self.steps[to_idx], self.steps[from_idx]
            self._render_steps()

    def _insert_step(self, index: int) -> None:
        new_step_id = f"step_{len(self.steps) + 1}"
        new_step = {
            "id": new_step_id,
            "agent_id": "default_agent",
            "task_id": "new_task",
            "input_mapping": {},
        }
        self.steps.insert(index, new_step)
        self.step_states[new_step_id] = "pending"
        self._render_steps()

    def _delete_step(self, index: int) -> None:
        step = self.steps.pop(index)
        self.step_states.pop(step.get("id"), None)
        self._render_steps()

    def _update_step_id(self, index: int, new_id: str) -> None:
        new_id = new_id.strip()
        if not new_id:
            return
        old_id = self.steps[index]["id"]
        if old_id != new_id:
            self.steps[index]["id"] = new_id
            self.step_states[new_id] = self.step_states.pop(old_id, "pending")

    # --- MAIN RENDER ENTRYPOINT ---

    def render(self) -> None:
        """Renders main interface layout interchangeable with ChatUI."""
        self._client = ui.context.client

        with ui.column().classes("w-full h-full p-0 gap-1.5 flex-col items-stretch"):
            # --- TOP CONTROL BAR ---
            with ui.row().classes(
                    "w-full items-center bg-slate-100 p-2 rounded-lg "
                    "border border-slate-200 gap-2 shadow-xs flex-none flex-nowrap"
            ):

                # 3. SESSION SELECT (Spans available space)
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
                    self.reset_session_button = (
                        ui.button(
                            icon="delete_sweep",
                            on_click=self.clear_session,
                        )
                        .props("flat round dense color=red size=sm")
                        .tooltip("Clear session state")
                    )

                    self.new_session_button = (
                        ui.button(
                            icon="add_circle",
                            on_click=self._create_new_session,
                        )
                        .props("flat round dense color=primary size=sm")
                        .tooltip("Create new session")
                    )

                # 4. FLOW SELECT (Spans available space)
                self.flow_select = (
                    ui.select(
                        options=[self.flow_id],
                        value=self.flow_id,
                        label="Flow",
                        on_change=self._on_flow_changed,
                    )
                    .props("dense options-dense outlined bg-white")
                    .classes("flex-1 min-w-[130px]")
                )

                with self.flow_select.add_slot("append"):
                    self.edit_flow_button = (
                        ui.button(
                            icon="edit",
                        )
                        .props("flat round dense color=primary size=sm")
                        .tooltip("Edit flow configuration")
                        .on("click.stop", self._emit_edit_flow)
                    )

                # 5. MEDIA PLAYER CONTROL BOX (Fixed width on the right)
                with ui.row().classes(
                        "items-center gap-0.5 bg-white border border-slate-300 rounded-md p-1 shadow-xs ml-auto flex-none"
                ):
                    # REWIND
                    self.btn_rewind = (
                        ui.button(
                            icon="fast_rewind",
                            on_click=self.clear_session,
                        )
                        .props("flat round dense color=grey-7 size=md")
                        .tooltip("Reset Session History (Rewind)")
                    )

                    # PLAY / PAUSE TOGGLE
                    self.btn_play_pause = (
                        ui.button(
                            icon="play_arrow",
                            on_click=self.toggle_play_pause,
                        )
                        .props("flat round dense color=positive size=md")
                        .tooltip("Execute Flow (Play)")
                    )

                    # STOP
                    self.btn_stop = (
                        ui.button(
                            icon="stop",
                            on_click=self.stop_flow_execution,
                        )
                        .props("flat round dense color=negative size=md")
                        .tooltip("Stop Execution")
                    )
                    self.btn_stop.set_enabled(False)

                # 1. REFRESH WORKSPACE (Ganz links)
                self.refresh_button = (
                    ui.button(
                        icon="refresh",
                        on_click=self.refresh_all,
                    )
                    .props("flat round dense color=grey-7")
                    .tooltip("Reload workspace")
                    .classes("flex-none")
                )
            # --- EXECUTION FEED CONTAINER ---
            with ui.column().classes(
                    "w-full h-[calc(100vh-230px)] overflow-y-auto p-3 bg-slate-50 "
                    "border border-slate-200 rounded-lg gap-3 items-stretch"
            ):
                self.steps_container = ui.column().classes(
                    "w-full gap-3 items-stretch p-0 m-0"
                )
                self.live_stream_container = ui.column().classes(
                    "w-full gap-3 items-stretch p-0 m-0"
                )

            # --- BOTTOM BAR (Status) ---
            with ui.row().classes(
                    "w-full items-center justify-between bg-white p-2 border border-slate-300 "
                    "rounded-lg shadow-xs flex-none"
            ):
                self.status_label = ui.label(
                    f"Status: {self.flow_status.upper()}"
                ).classes("text-xs font-bold text-slate-500 uppercase tracking-wider px-2")