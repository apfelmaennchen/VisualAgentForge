"""
Visual Agent Forge - Dashboard
==============================
One page for what is running, what ran, what waits for a person and what it
cost: flow runs and chat jobs of the project (also those started by the
`vaf` CLI or cron), review steps and tool approvals waiting for a decision,
and model usage per agent.

Rows open the run in *Flows* or the session in the *Workbench* through the
`on_open` callback of the page, which swaps the main view. The inspector
column (`side`) shows Ollama and the models, project statistics and the
model usage while the dashboard is open.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components import dashboard_router, project_events
from visual_agent_forge.frontend.components.flow_ui.flow_ui import RUN_STATUS_COLOR
from visual_agent_forge.frontend.components.flow_ui.trigger_editor_model import KIND_ICON
from visual_agent_forge.frontend.components.flow_ui.trigger_panel import OUTCOME_COLOR, describe, fire_text, when
from visual_agent_forge.schemas.dashboard import (
    ActivityItem,
    CleanupRequest,
    DashboardResponse,
    SystemInfo,
    WaitingItem,
)
from visual_agent_forge.frontend.components.session_manager import SessionManagerUI
from visual_agent_forge.setup_check import format_size

OpenTarget = dict[str, Any]
REFRESH_SECONDS = 5.0
# Checking Ollama costs a request (seconds when it does not answer)
SYSTEM_REFRESH_SECONDS = 30.0
WINDOWS = {1: "24 hours", 7: "7 days", 30: "30 days"}
STATUS_FILTERS = {
    "all": "All",
    "running": "Running",
    "awaiting_input": "Waiting",
    "failed": "Failed",
    "completed": "Completed",
}
CLEANUP_AGES = {0: "any age", 1: "older than 1 day", 7: "older than 7 days", 30: "older than 30 days"}
KIND_FILTERS = {"all": "All", "flow_run": "Flows", "chat_job": "Chats"}
STATUS_LABEL = {"awaiting_input": "waiting", "running": "running"}


def ago(moment: datetime | None, now: datetime | None = None) -> str:
    """'just now', '5 min ago', '3 h ago', '2 d ago'."""
    if moment is None:
        return ""
    seconds = ((now or datetime.now(timezone.utc)) - moment).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} d ago"


def duration(item: ActivityItem, now: datetime | None = None) -> str:
    """Run time so far (running) or until the end: '45s', '3m 05s', '2h 10m'.
    Empty for runs that wait (paused, review step): they have no end yet."""
    if item.status in ("paused", "awaiting_input", "queued"):
        return ""
    end = item.finished_at or now or datetime.now(timezone.utc)
    seconds = max(0, int((end - item.started_at).total_seconds()))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"


def tokens(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 10_000:
        return f"{count / 1000:.0f}k"
    if count >= 1000:
        return f"{count / 1000:.1f}k"
    return str(count)


def size(count: int) -> str:
    return format_size(count) if count else "0 B"


def plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def definitions_line(info: SystemInfo) -> str:
    p = info.project
    line = " · ".join(plural(n, w) for n, w in
                      ((p.agents, "agent"), (p.tasks, "task"), (p.flows, "flow"), (p.skills, "skill")))
    return line + (f" (+{p.builtin_skills} built-in)" if p.builtin_skills else "")


def knowledge_line(info: SystemInfo) -> str:
    p = info.project
    return f"{plural(p.knowledge_files, 'file')}, {p.indexed_files} indexed · {plural(p.chunks, 'chunk')}"


def filter_activity(items: list[ActivityItem], status: str, kind: str) -> list[ActivityItem]:
    return [
        item for item in items
        if (status == "all" or item.status == status) and (kind == "all" or item.kind == kind)
    ]


def open_target(item: ActivityItem | WaitingItem) -> OpenTarget:
    """Where a row leads: the flow run in Flows, or the session in the Workbench."""
    if isinstance(item, WaitingItem):
        if item.execution_id:
            return {"view": "flows", "flow_id": item.flow_id, "execution_id": item.execution_id}
        return {"view": "workbench", "session_id": item.session_id, "agent_id": item.title}
    if item.kind == "flow_run":
        return {"view": "flows", "flow_id": item.title, "execution_id": item.id}
    return {"view": "workbench", "session_id": item.session_id, "agent_id": item.title}


LOG_LEVELS = {"DEBUG": "Debug", "INFO": "Info", "WARNING": "Warning", "ERROR": "Error"}
LOG_LIMITS = [100, 300, 1000]
LOG_REFRESH_SECONDS = 3
LOG_COLORS = {"WARNING": "text-amber-300", "ERROR": "text-rose-400", "CRITICAL": "text-rose-400",
              "DEBUG": "text-slate-500"}


class DashboardUI:
    def __init__(
        self,
        api_client: Any,
        on_open: Callable[[OpenTarget], Awaitable[None]],
        side: ui.column | None = None,
    ):
        self.api_client = api_client
        self.on_open = on_open
        self.side = side
        self.system: SystemInfo | None = None
        self._loading_system = False
        self.days = 7
        self.status_filter = "all"
        self.kind_filter = "all"
        self.data: DashboardResponse | None = None
        self._last_json: str | None = None
        self._loading = False

        # "activity" (runs, chats, waiting items), "sessions" (the session
        # manager) or "log" (the VAF log file)
        self.view = "activity"
        self.sessions = SessionManagerUI(api_client, on_open)
        self.session_controls: ui.row | None = None
        self.session_body: ui.column | None = None
        self.log_level = "INFO"
        self.log_filter = ""
        self.log_limit = 300
        self.log_follow = True
        self._log_key: tuple | None = None
        self.log_box: ui.column | None = None
        self.log_path_label: ui.label | None = None
        self.activity_controls: ui.row | None = None
        self.log_controls: ui.row | None = None
        self.activity_body: ui.column | None = None
        self.log_body: ui.column | None = None

        self.tiles_box: ui.row | None = None
        self.waiting_box: ui.column | None = None
        self.activity_box: ui.column | None = None
        self.triggers_card: ui.card | None = None
        self.triggers_box: ui.column | None = None
        self.triggers_label: ui.label | None = None
        self._triggers_stale = False  # a trigger fired or was switched: read again
        self.usage_box: ui.column | None = None
        self.system_box: ui.column | None = None
        self.project_box: ui.column | None = None
        self.updated_label: ui.label | None = None
        self.status_toggle: ui.select | None = None

    # --- lifecycle ---------------------------------------------------------

    def render(self) -> None:
        with ui.column().classes("w-full h-full p-0 gap-2 items-stretch no-wrap"):
            with ui.row().classes(
                "w-full items-center gap-2 bg-slate-100 p-2 rounded-lg border border-slate-200 "
                "shadow-xs no-wrap flex-none"
            ):
                ui.toggle({"activity": "Activity", "sessions": "Sessions", "log": "Log"}, value=self.view,
                          on_change=lambda e: self._set_view(e.value)).props(
                    "dense no-caps toggle-color=primary"
                ).classes("flex-none").tooltip(
                    "Activity: runs, chats and what waits. Sessions: archive or delete them. Log: the VAF log file."
                )
                # Filters of the run list, in the top bar like the chat's and
                # the flow view's selectors
                select_props = "dense options-dense outlined bg-white"
                with ui.row().classes("flex-1 items-center gap-2 no-wrap") as self.activity_controls:
                    self.status_toggle = ui.select(
                        STATUS_FILTERS, value=self.status_filter, label="Status",
                        on_change=self._on_status_filter,
                    ).props(select_props).classes("flex-1 min-w-[110px]")
                    ui.select(
                        KIND_FILTERS, value=self.kind_filter, label="Show", on_change=self._on_kind_filter
                    ).props(select_props).classes("flex-1 min-w-[90px]")
                    ui.select(
                        WINDOWS, value=self.days, label="Period", on_change=self._on_window_changed
                    ).props(select_props).classes("flex-1 min-w-[100px]").tooltip(
                        "Time window of the list, counts and usage"
                    )
                    ui.button(icon="cleaning_services", on_click=self._cleanup_dialog).props(
                        "flat round dense color=grey-7"
                    ).tooltip("Clean up the run history")
                with ui.row().classes("flex-1 items-center gap-2 no-wrap") as self.log_controls:
                    ui.select(LOG_LEVELS, value=self.log_level, label="Level",
                              on_change=lambda e: self._log_option("log_level", e.value)
                              ).props(select_props).classes("w-32")
                    ui.input(label="Filter", placeholder="text in the message or file",
                             on_change=lambda e: self._log_option("log_filter", e.value or "")
                             ).props("dense outlined clearable bg-white debounce=400").classes("flex-1 min-w-[140px]")
                    ui.select(LOG_LIMITS, value=self.log_limit, label="Entries",
                              on_change=lambda e: self._log_option("log_limit", e.value)
                              ).props(select_props).classes("w-24")
                    ui.checkbox("Follow", value=self.log_follow,
                                on_change=lambda e: self._log_option("log_follow", e.value)
                                ).props("dense").classes("text-xs flex-none").tooltip(
                        "Reload every few seconds and keep the newest entries in view"
                    )
                self.log_controls.set_visibility(False)
                with ui.row().classes("flex-1 items-center gap-2 no-wrap") as self.session_controls:
                    self.sessions.render_controls()
                self.session_controls.set_visibility(False)
                with ui.button(icon="refresh", on_click=self._reload_all).props(
                    "flat round dense color=grey-7"
                ):
                    with ui.tooltip():
                        self.updated_label = ui.label("Reload")

            body = ui.column().classes(
                "w-full flex-1 overflow-y-auto p-3 bg-slate-50 border border-slate-200 rounded-lg "
                "gap-3 items-stretch no-wrap"
            )
            self.activity_body = body
            with body:
                self.tiles_box = ui.row().classes("w-full gap-2 no-wrap")
                with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
                    ui.label("WAITING FOR YOU").classes("text-xs font-bold text-slate-600")
                    self.waiting_box = ui.column().classes("w-full gap-1")
                with ui.card().classes("w-full p-3 gap-2 shadow-xs") as self.triggers_card:
                    self.triggers_label = ui.label("TRIGGERS").classes("text-xs font-bold text-slate-600")
                    self.triggers_box = ui.column().classes("w-full gap-0")
                self.triggers_card.set_visibility(False)
                with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
                    ui.label("RUNS AND CHATS").classes("text-xs font-bold text-slate-600")
                    self.activity_box = ui.column().classes("w-full gap-0")

            with ui.column().classes(
                "w-full flex-1 overflow-y-auto p-3 bg-slate-50 border border-slate-200 rounded-lg "
                "gap-2 items-stretch no-wrap"
            ) as self.session_body:
                self.sessions.render_body()
            self.session_body.set_visibility(False)

            with ui.column().classes(
                "w-full flex-1 overflow-y-auto p-3 bg-slate-900 border border-slate-700 rounded-lg "
                "gap-0 items-stretch no-wrap"
            ) as self.log_body:
                self.log_path_label = ui.label("").classes("text-[10px] font-mono text-slate-400 pb-1")
                self.log_box = ui.column().classes("w-full gap-0")
            self.log_body.set_visibility(False)

        # Statistics and system information in the inspector column; without
        # one (e.g. a narrow layout) below the list
        with self.side if self.side is not None else body:
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.icon("monitor_heart", color="primary").classes("text-xl")
                ui.label("SYSTEM AND STATISTICS").classes("text-xs font-bold text-slate-600")
            with ui.column().classes("w-full flex-1 overflow-y-auto gap-3 items-stretch no-wrap"):
                with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
                    ui.label("MODEL USAGE").classes("text-xs font-bold text-slate-600")
                    self.usage_box = ui.column().classes("w-full gap-0")
                with ui.card().classes("w-full p-3 gap-1 shadow-xs"):
                    ui.label("PROJECT").classes("text-xs font-bold text-slate-600")
                    self.project_box = ui.column().classes("w-full gap-1")
                with ui.card().classes("w-full p-3 gap-1 shadow-xs"):
                    self.system_box = ui.column().classes("w-full gap-1")

        ui.timer(REFRESH_SECONDS, self.refresh)
        project_events.of(self.api_client).subscribe(self._note_event)
        ui.timer(0.5, self._apply_events)
        ui.timer(SYSTEM_REFRESH_SECONDS, self.refresh_system)
        ui.timer(LOG_REFRESH_SECONDS, self._follow_log)

    async def initialize(self) -> None:
        await self.refresh(force=True)
        await self.refresh_system()

    async def _reload_all(self) -> None:
        if self.view == "log":
            await self.refresh_log(force=True)
            return
        if self.view == "sessions":
            await self.sessions.refresh()
            return
        await self.refresh(force=True)
        await self.refresh_system()

    # --- log view ----------------------------------------------------------

    async def _set_view(self, view: str | None) -> None:
        if view not in ("activity", "sessions", "log") or view == self.view:
            return
        self.view = view
        for element, visible in (
            (self.activity_controls, view == "activity"), (self.activity_body, view == "activity"),
            (self.session_controls, view == "sessions"), (self.session_body, view == "sessions"),
            (self.log_controls, view == "log"), (self.log_body, view == "log"),
        ):
            if element:
                element.set_visibility(visible)
        if view == "log":
            await self.refresh_log(force=True)
        elif view == "sessions":
            await self.sessions.refresh()

    async def _log_option(self, name: str, value: Any) -> None:
        setattr(self, name, value)
        if self.view == "log":
            await self.refresh_log(force=True)

    async def _follow_log(self) -> None:
        if self.view == "log" and self.log_follow:
            await self.refresh_log()

    async def refresh_log(self, force: bool = False) -> None:
        if self.log_box is None:
            return
        data, err = await self.api_client.dashboard.log(self.log_limit, self.log_level, self.log_filter)
        if err or data is None:
            if force:
                ui.notify(f"Log: {err}", color="warning")
            return
        key = (data.size, len(data.entries), self.log_level, self.log_filter, self.log_limit)
        if not force and key == self._log_key:
            return  # nothing new
        self._log_key = key
        if self.log_path_label:
            self.log_path_label.set_text(f"{data.path} · {size(data.size)} · newest {len(data.entries)} entries")
        self.log_box.clear()
        with self.log_box:
            if not data.entries:
                ui.label("No entries (yet) for this level and filter.").classes("text-xs text-slate-400")
            for entry in data.entries:
                self._log_row(entry)
        if self.log_follow and self.log_body:
            self.log_body.run_method("scrollTo", {"top": 999999, "behavior": "instant"})

    @staticmethod
    def _log_row(entry: Any) -> None:
        color = LOG_COLORS.get(entry.level, "text-slate-300")
        with ui.row().classes("w-full gap-2 no-wrap items-start font-mono text-[11px] leading-snug py-px"):
            ui.label(entry.time[11:]).classes("text-slate-500 flex-none").tooltip(entry.time)
            ui.label(entry.level).classes(f"{color} font-bold flex-none w-16")
            ui.label(entry.message).classes(f"{color} flex-1 min-w-0 whitespace-pre-wrap break-words")
            ui.label(entry.source).classes("text-slate-600 flex-none hidden xl:block")

    async def refresh_system(self) -> None:
        if self._loading_system or self.system_box is None:
            return
        self._loading_system = True
        try:
            info, err = await self.api_client.dashboard.system()
        finally:
            self._loading_system = False
        if err or info is None:
            return
        if self.system is not None and info.model_dump_json() == self.system.model_dump_json():
            return
        self.system = info
        self._render_system()

    def dispose(self) -> None:
        """The project's event listener; the timers go with the elements."""
        project_events.of(self.api_client).unsubscribe(self._note_event)

    def _note_event(self, event: Any) -> None:
        if event is None or event.kind == "triggers_changed":
            self._triggers_stale = True

    async def _apply_events(self) -> None:
        """A fire shows at once, not with the next refresh."""
        if self._triggers_stale:
            self._triggers_stale = False
            await self.refresh(force=True)

    # --- data --------------------------------------------------------------

    async def refresh(self, force: bool = False) -> None:
        if self._loading or self.tiles_box is None:
            return
        self._loading = True
        try:
            data, err = await self.api_client.dashboard.get(days=self.days)
        finally:
            self._loading = False
        if err:
            if force:
                ui.notify(f"Dashboard: {err}", color="warning")
            return
        if self.updated_label:
            self.updated_label.set_text(f"Reload (updated {datetime.now():%H:%M:%S})")
        as_json = data.model_dump_json()
        # Rebuild only on changes: a rebuild every few seconds would flicker
        # and close open tooltips. Running rows still need their clock.
        if not force and as_json == self._last_json and not data.counts.running and not data.counts.queued:
            return
        self._last_json = as_json
        self.data = data
        self._render_all()

    async def _on_window_changed(self, e: Any) -> None:
        self.days = int(e.value)
        await self.refresh(force=True)

    def _on_status_filter(self, e: Any) -> None:
        self.status_filter = e.value or "all"
        self._render_tiles()
        self._render_activity()

    def _on_kind_filter(self, e: Any) -> None:
        self.kind_filter = e.value or "all"
        self._render_activity()

    async def _open(self, target: OpenTarget) -> None:
        await self.on_open(target)

    async def _cleanup_dialog(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[360px] max-w-[460px]"):
            ui.label("Clean up the run history").classes("text-sm font-bold")
            flow_runs = ui.checkbox("Finished flow runs (completed, failed, cancelled)", value=True)
            chat_jobs = ui.checkbox("Finished chat jobs", value=True)
            waiting = ui.checkbox("Also runs waiting for a review or paused", value=False)
            ui.label("Their review can no longer be answered.").classes(
                "text-xs text-amber-700 -mt-2 ml-10"
            ).bind_visibility_from(waiting, "value")
            age = ui.select(CLEANUP_AGES, value=1, label="Last update").props(
                "dense options-dense outlined"
            ).classes("w-full")
            ui.label(
                "Running runs and chats stay. Chat histories, work files and the model "
                "usage are kept; runs removed here can no longer be restarted."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Clean up", icon="cleaning_services", on_click=lambda: dialog.submit(CleanupRequest(
                    older_than_days=age.value or 0,
                    flow_runs=flow_runs.value,
                    chat_jobs=chat_jobs.value,
                    waiting_runs=waiting.value,
                ))).props("color=negative")
        request = await dialog
        dialog.delete()
        if request is None:
            return
        result, err = await self.api_client.dashboard.cleanup(request)
        if err or result is None:
            ui.notify(err or "Cleanup failed.", color="negative")
            return
        ui.notify(
            f"Removed {plural(result.flow_runs, 'flow run')} and {plural(result.chat_jobs, 'chat job')}.",
            color="positive",
        )
        await self.refresh(force=True)

    async def _retry(self, item: ActivityItem) -> None:
        _, err = await self.api_client.flows.resume(item.id)
        if err:
            ui.notify(f"Could not retry: {err}", color="negative")
            return
        ui.notify(f"'{item.title}' continues at the failed step.", color="positive")
        await self.refresh(force=True)

    # --- rendering ---------------------------------------------------------

    def _render_all(self) -> None:
        self._render_tiles()
        self._render_waiting()
        self._render_triggers()
        self._render_activity()
        self._render_usage()

    def _tile(self, label: str, value: int, icon: str, color: str, status: str) -> None:
        active = self.status_filter == status
        with ui.card().classes(
            "flex-1 p-3 gap-0 shadow-xs cursor-pointer hover:bg-slate-50 "
            + ("ring-2 ring-sky-400" if active else "")
        ).on("click", lambda s=status: self._select_status(s)):
            with ui.row().classes("items-center gap-2 no-wrap"):
                ui.icon(icon, color=color if value else "grey-5").classes("text-2xl")
                ui.label(str(value)).classes("text-2xl font-bold text-slate-800")
            ui.label(label).classes("text-xs text-slate-500")

    def _select_status(self, status: str) -> None:
        self.status_filter = "all" if self.status_filter == status else status
        if self.status_toggle:
            self.status_toggle.set_value(self.status_filter)  # re-renders via on_change

    def _render_tiles(self) -> None:
        if not self.tiles_box or not self.data:
            return
        counts = self.data.counts
        self.tiles_box.clear()
        with self.tiles_box:
            running_label = f"running · {counts.queued} queued" if counts.queued else "running"
            self._tile(running_label, counts.running, "play_circle", "primary", "running")
            self._tile("waiting for you", counts.waiting, "front_hand", "warning", "awaiting_input")
            self._tile("failed", counts.failed,
                       "error", "negative", "failed")
            self._tile("completed", counts.completed, "check_circle", "positive", "completed")

    def _render_waiting(self) -> None:
        if not self.waiting_box or not self.data:
            return
        self.waiting_box.clear()
        with self.waiting_box:
            if not self.data.waiting:
                ui.label("Nothing waits for you.").classes("text-xs text-slate-400")
            for item in self.data.waiting:
                review = item.kind == "review"
                with ui.row().classes(
                    "w-full items-center gap-2 no-wrap p-2 rounded-md bg-amber-50 border border-amber-200"
                ):
                    ui.icon("rate_review" if review else "gpp_maybe", color="warning").classes("text-lg")
                    with ui.column().classes("gap-0 flex-1 min-w-0"):
                        ui.label(
                            f"{item.title} · {'review step' if review else 'approval'}: {item.detail}"
                        ).classes("text-sm text-slate-800 truncate")
                        sub = f"session {item.session_id} · {ago(item.since)}"
                        if item.arguments:
                            sub = f"{item.arguments} · {sub}"
                        ui.label(sub).classes("text-xs text-slate-500 truncate")
                    ui.button("Open", icon="open_in_new",
                              on_click=lambda i=item: self._open(open_target(i))).props(
                        "dense no-caps color=warning"
                    )

    def _render_triggers(self) -> None:
        """The switched-on triggers of all flows: what each watches, when it
        fires next or what it did last; a click opens the flow's panel."""
        if not self.triggers_box or not self.triggers_card or not self.data:
            return
        on, off = self.data.triggers, self.data.triggers_off
        self.triggers_card.set_visibility(bool(on or off))
        if self.triggers_label:
            self.triggers_label.set_text(f"TRIGGERS · {len(on)} on" + (f", {off} off" if off else ""))
        self.triggers_box.clear()
        with self.triggers_box:
            if not on:
                ui.label("All triggers are off; switch one on in its flow (Flows › Run › Triggers).").classes(
                    "text-xs text-slate-400")
            for info in on:
                self._trigger_row(info)

    def _trigger_row(self, info: Any) -> None:
        target = {"view": "flows", "flow_id": info.flow_id, "show_triggers": True}
        with ui.row().classes(
            "w-full items-center gap-2 no-wrap px-1 py-1 border-b border-slate-100 hover:bg-slate-50 cursor-pointer"
        ).on("click", lambda t=target: self._open(dict(t))):
            ui.icon(KIND_ICON.get(info.kind, "bolt"), color="negative" if info.problem else "grey-7").classes(
                "text-base")
            with ui.column().classes("flex-1 min-w-0 gap-0"):
                ui.label(f"{info.flow_id} · {info.id}").classes("text-sm text-slate-800 truncate")
                detail = info.problem or describe(info)
                ui.label(detail).classes(
                    "text-[11px] truncate " + ("text-rose-600" if info.problem else "text-slate-500 font-mono")
                ).tooltip(detail)
            if info.waiting:
                ui.badge(f"{info.waiting} waiting", color="warning").classes("text-[10px]")
            if info.next_fire:
                ui.label(f"next {when(info.next_fire)}").classes("text-xs text-slate-500 whitespace-nowrap")
            elif info.recent:
                last = info.recent[0]
                ui.badge(last.outcome, color=OUTCOME_COLOR.get(last.outcome, "grey-6")).classes("text-[10px]")
                ui.label(when(last.fired_at)).classes("text-xs text-slate-500 whitespace-nowrap").tooltip(
                    fire_text(last))
            else:
                ui.label("not fired yet").classes("text-xs text-slate-400 whitespace-nowrap")

    def _render_activity(self) -> None:
        if not self.activity_box or not self.data:
            return
        items = filter_activity(self.data.activity, self.status_filter, self.kind_filter)
        now = datetime.now(timezone.utc)
        self.activity_box.clear()
        with self.activity_box:
            if not items:
                ui.label("No runs or chats in this window." if not self.data.activity
                         else "Nothing matches the filter.").classes("text-xs text-slate-400")
            for item in items:
                self._activity_row(item, now)

    def _activity_row(self, item: ActivityItem, now: datetime) -> None:
        flow = item.kind == "flow_run"
        with ui.row().classes(
            "w-full items-center gap-2 no-wrap px-1 py-1.5 border-b border-slate-100 "
            "hover:bg-slate-50 cursor-pointer"
        ).on("click", lambda i=item: self._open(open_target(i))):
            ui.icon("account_tree" if flow else "chat", color="grey-7").classes("text-base").tooltip(
                "Flow run" if flow else "Chat"
            )
            ui.badge(STATUS_LABEL.get(item.status, item.status),
                     color=RUN_STATUS_COLOR.get(item.status, "grey-6")).classes("w-20 flex-none justify-center")
            with ui.column().classes("gap-0 flex-1 min-w-0 overflow-hidden"):
                title = item.title + (f" · {item.progress}" if item.progress else "")
                ui.label(title).classes("w-full text-sm text-slate-800 truncate")
                if item.error:
                    ui.label(item.error).classes("w-full text-xs text-rose-600 truncate").tooltip(item.error)
                else:
                    ui.label(f"session {item.session_id}").classes("w-full text-xs text-slate-500 truncate")
            ui.label(ago(item.started_at, now)).classes(
                "text-xs text-slate-500 w-16 flex-none text-right whitespace-nowrap"
            )
            ui.label(duration(item, now)).classes(
                "text-xs text-slate-500 w-14 flex-none text-right whitespace-nowrap"
            ).tooltip(
                "running for" if item.status == "running" else "duration"
            )
            if flow and item.status == "failed":
                ui.button(icon="replay").props("flat round dense size=sm color=negative").tooltip(
                    "Retry: continue at the failed step"
                ).on("click.stop", lambda i=item: self._retry(i))
            else:
                ui.element("div").classes("w-8")

    def _render_usage(self) -> None:
        if not self.usage_box or not self.data:
            return
        self.usage_box.clear()
        with self.usage_box:
            if not self.data.usage:
                ui.label("No model calls in this window.").classes("text-xs text-slate-400")
                return
            for u in self.data.usage:
                total = f"{u.wall_seconds / 60:.1f} min" if u.wall_seconds >= 60 else f"{u.wall_seconds:.0f}s"
                with ui.column().classes("w-full gap-0 py-1 border-b border-slate-100"):
                    with ui.row().classes("w-full items-baseline gap-2 no-wrap"):
                        ui.label(u.agent_id).classes("text-sm text-slate-800 truncate")
                        ui.label(u.model).classes("text-xs text-slate-500 truncate")
                    ui.label(
                        f"{plural(u.turns, 'turn')} · {tokens(u.prompt_tokens)} in / "
                        f"{tokens(u.output_tokens)} out tokens · avg {u.avg_seconds:.1f}s · total {total}"
                    ).classes("text-xs text-slate-600")
            ui.label(f"Last {WINDOWS.get(self.days, f'{self.days} days')}, all agents incl. flow steps "
                     "and sub-agents.").classes("text-[11px] text-slate-400")

    @staticmethod
    def _heading(text: str, extra: str = "") -> None:
        ui.label(text).classes(f"text-xs font-bold text-slate-600 {extra}")

    def _fact(self, icon: str, text: str, tooltip: str | None = None, color: str = "grey-7") -> None:
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.icon(icon, color=color).classes("text-base")
            label = ui.label(text).classes("text-xs text-slate-700 truncate")
            if tooltip:
                label.tooltip(tooltip)

    def _render_system(self) -> None:
        info = self.system
        if info is None or self.system_box is None or self.project_box is None:
            return
        p = info.project
        self.project_box.clear()
        with self.project_box:
            self._fact("folder", f"{p.name} · {p.path}", p.path)
            self._fact("description", definitions_line(info))
            self._fact("menu_book", f"Knowledge: {knowledge_line(info)}",
                       "Files in knowledge/ and in the search index (vaf knowledge reindex)")
            self._fact("forum", f"{plural(p.sessions, 'session')} · database {size(p.db_bytes)} · "
                                f"work files {size(p.workbench_bytes)}")
        ollama = info.ollama
        self.system_box.clear()
        with self.system_box:
            self._heading("BACKENDS")
            if info.router is not None:
                dashboard_router.render(info.router, ollama, self._fact)
            elif ollama.reachable:
                version = f" {ollama.version}" if ollama.version else ""
                self._fact("check_circle", f"Ollama{version} answers at {ollama.url}", color="positive")
            else:
                self._fact("error", f"Ollama does not answer at {ollama.url}", ollama.error, color="negative")
            self._heading("VAF DEFAULT MODELS", "pt-2")
            for model in ollama.models:
                if model.installed:
                    icon, color, state = "check_circle", "positive", "installed"
                elif not ollama.reachable:
                    icon, color, state = "help", "grey-5", "unknown"
                else:
                    icon, color = ("error", "negative") if model.required else ("remove_circle_outline", "grey-5")
                    state = "missing" if model.required else "not installed (optional)"
                self._fact(icon, f"{model.name} · {model.role} · {state}", model.purpose, color=color)
            ui.separator().classes("my-1")
            self._fact("info", f"Visual Agent Forge {info.version} · data in {info.vaf_dir}")
