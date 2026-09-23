from __future__ import annotations

import asyncio
import uuid
from typing import Any

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient
from visual_agent_forge.frontend.components.chat_ui.file_staging import FileStaging
from visual_agent_forge.frontend.components.chat_ui.render_message_step import render_message_step
from visual_agent_forge.frontend.components.chat_ui.render_telemetry import render_extended_telemetry
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.chat_ui.session_job_store import SessionJobStore, JobState


class ChatUI:
    """NiceGUI Execution Feed component for interacting with the Visual Agent Forge backend."""

    def __init__(
        self,
        api_client: BackendApiClient,
        job_store: SessionJobStore,
        app_instance: Any = None,
        agent_id: str = "default_agent",
        session_id: str = "default_session",
    ):
        self.api_client: BackendApiClient = api_client
        self.job_store: SessionJobStore = job_store
        self.app = app_instance
        self.agent_id = agent_id
        self.session_id = session_id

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

        # Inkrementeller Live-Render-Zustand (nicht bei jedem Poll-Tick verworfen!)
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

        # Store Observer registrieren
        self.job_store.subscribe(self._poll_store_state)

    # --- LIFECYCLE MANAGEMENT ---

    async def initialize(self) -> None:
        await self.refresh_all()

    # --- STORE OBSERVER & MAIN-THREAD POLLING ---

    def _on_job_store_update(self, session_id: str, job_state: JobState) -> None:
        if session_id != self.session_id:
            return
        # Sofortiges UI-Update triggern, wenn Store Events feuert
        self._poll_store_state()


    def _poll_store_state(
        self, session_id=None, job_state=None, *args, **kwargs
    ) -> None:
        """Sicherer Handler für Store-Subscriber UND ui.timer."""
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

            # Wenn der Store ein Update schickt (job_state ist da), erzwingen wir das Redraw sofort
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

    def _emit_edit_agent(self) -> None:
        self._emit_inspector_event(mode="agent_config")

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

        # Status VOR dem Cancel-Request setzen, damit _stream_worker den
        # Verbindungsabbruch sicher als gewollten Abbruch erkennt (Race),
        # UND damit _render_live_job automatisch _finalize_after_job anstößt
        # (lädt Historie nach, rendert, räumt danach den Live-Bereich auf).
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

            # DB-Historie rendern (vergangene, bereits abgeschlossene Turns)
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
                    flow_exec_id = telemetry.get("flow_execution_id")

                    audit_parts = [f"AGENT: {agent_name}"]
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

                        if telemetry:
                            render_extended_telemetry(telemetry)

        self._scroll_to_bottom()

    def _reset_live_job(self) -> None:
        """Wirft den Live-Bereich sauber weg (Job fertig/abgebrochen/Session gewechselt)."""
        if self.live_stream_container and self.live_stream_container._is_safe_to_interact():
            with self.live_stream_container:
                self.live_stream_container.clear()
        self._live_job_id = None
        self._live_steps_container = None
        self._live_rendered_steps = []
        self._live_final_md = None
        self._live_final_text = None

    async def _finalize_after_job(self, finished_job_id: str, job_session_id: str) -> None:
        """Läuft NACH Jobende: lädt die DB-Historie nach und rendert sie, und
        leert den Live-Bereich erst DANACH. Sonst verschwindet die finale
        Antwort kurz, bevor die Historie nachgezogen ist.
        """
        try:
            # Nur relevant, falls wir währenddessen noch in derselben Session
            # sind bzw. dorthin zurückgewechselt sind.
            if self.session_id == job_session_id:
                await self.fetch_remote_history()
        finally:
            if self._client and self._client.has_socket_connection:
                with self._client:
                    # Nur aufräumen/rendern, wenn zwischenzeitlich nicht schon
                    # ein neuerer Job denselben Live-Bereich übernommen hat.
                    if self._live_job_id == finished_job_id:
                        if self.session_id == job_session_id:
                            self._render_messages()
                        self._reset_live_job()
                    self._pending_finalize = False
                    self._update_ui_state()
            else:
                self._pending_finalize = False

    def _render_live_job(self, active_job: JobState | None) -> None:
        """Rendert den laufenden Job INKREMENTELL in einem eigenen, persistenten
        Container — im Gegensatz zu _render_messages() wird hier NICHT bei jedem
        Poll-Tick alles weggeworfen und neu aufgebaut. Neue Steps werden angehängt
        (dabei klappen die vorherigen zu), bestehende Steps werden nur inhaltlich
        aktualisiert (set_content), damit man das Streaming innerhalb eines
        Containers auch tatsächlich sieht. Reihenfolge bleibt dadurch stabil.
        """
        if (
            not self.live_stream_container
            or not self.live_stream_container._is_safe_to_interact()
        ):
            return

        if active_job is None or active_job.status != "running":
            if self._live_job_id is not None and not self._pending_finalize:
                # WICHTIG: nicht sofort leeren! Erst DB-Historie nachladen und
                # rendern, sonst verschwindet die finale Antwort kurzzeitig,
                # bis manuell neu geladen wird.
                self._pending_finalize = True
                self._finalize_task = asyncio.create_task(
                    self._finalize_after_job(self._live_job_id, self.session_id)
                )
            return

        # Neuer Job (gerade gestartet, oder in laufende Session hinein gewechselt)
        # -> Container einmalig neu aufbauen, danach nur noch inkrementell ändern.
        if active_job.job_id != self._live_job_id:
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
            # Neue Steps anhängen — dabei die vorherigen einklappen, exakt wie
            # in der alten stream_renderer.py-Logik.
            while len(self._live_rendered_steps) < len(steps):
                idx = len(self._live_rendered_steps)
                step_data = steps[idx]

                for entry in self._live_rendered_steps:
                    exp = entry.get("exp")
                    if exp and hasattr(exp, "value"):
                        exp.value = False

                # render_message_step kennt nur "thinking"/"thought" bzw. die
                # Tool-Varianten. Laufende Denkschritte kommen vom Backend aber
                # als "thinking_live" — ohne Normalisierung landet das im
                # (None, None)-Fallback und wird gar nicht gerendert.
                raw_type = str(step_data.get("type", "thinking")).lower()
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

            # Inhalt bereits vorhandener Steps live aktualisieren (statt neu
            # anzulegen) — das ist der Teil, der das Streaming sichtbar macht.
            for idx, step_data in enumerate(steps):
                if idx >= len(self._live_rendered_steps):
                    continue
                entry = self._live_rendered_steps[idx]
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

            # Finale Antwort: Card einmalig anlegen, danach nur den Text updaten.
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

    async def submit_prompt(self) -> None:
        if not self.input_field:
            return

        user_text = self.input_field.value
        if not user_text and not self.file_staging.staged_files:
            return

        bound_agent_id = self.agent_id
        user_text_cache = self.input_field.value
        self.input_field.value = ""

        full_payload = self.file_staging.prepare_user_payload(
            user_text_cache, self.session_id
        )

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

    async def _on_session_changed(self, e: Any) -> None:
        new_session = e.value if hasattr(e, "value") else e
        if not new_session or new_session == self.session_id:
            return

        self.session_id = str(new_session)
        self.file_staging.clear()

        await self.fetch_remote_history()
        self._update_ui_state()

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

        # Polling-Timer aufsetzen, um Live-Events butterweich im Hauptthread anzuzeigen
        ui.timer(0.1, self._poll_store_state)

        with ui.column().classes("w-full h-full p-0 gap-1.5 flex-col items-stretch"):
            # --- TOP CONTROL BAR (ohne Project Selector) ---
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
                    .classes("flex-1 min-w-[150px]")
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

            # --- EXECUTION FEED CONTAINER ---
            with ui.column().classes(
                "w-full h-[calc(100vh-200px)] overflow-y-auto p-3 bg-slate-50 "
                "border border-slate-200 rounded-lg gap-3 items-stretch"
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

                self.input_field = (
                    ui.input(placeholder="Type message or attach files...")
                    .props("borderless dense")
                    .classes("flex-grow px-2")
                )
                self.input_field.on("keydown.enter", self.submit_prompt)

                self.send_button = ui.button(
                    icon="send", on_click=self.submit_prompt
                ).props("round flat color=primary")