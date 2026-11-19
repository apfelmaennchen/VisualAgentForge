"""
Visual Agent Forge - Session Manager (Dashboard › Sessions)
===========================================================
All sessions of the project with their size, last use and what they started
with; filter them, open one in the Workbench, download one as JSON,
archive (kept whole, out of the session selectors) or delete them, one by
one or the selected ones.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components import session_download
from visual_agent_forge.schemas.sessions import SessionSummary
from visual_agent_forge.setup_check import format_size

KINDS = {"all": "All", "chat": "Chats", "flow": "Flow runs", "test": "Tests"}
KIND_ICONS = {"chat": ("chat", "Chat"), "flow": ("account_tree", "Flow run"),
              "test": ("science", "Test session of the Agents, Tasks or Skills view")}
AGES = {0: "Any time", 7: "Unused for 7 days", 30: "Unused for 30 days", 90: "Unused for 90 days"}


def matches(item: SessionSummary, text: str, kind: str, days: int, archived: bool,
            now: datetime | None = None) -> bool:
    """Whether a session passes the manager's filters: words in its name or
    first prompt, its kind, unused for `days`, archived ones only with
    `archived`."""
    if item.archived and not archived:
        return False
    if kind != "all" and item.kind != kind:
        return False
    if days:
        now = now or datetime.now(timezone.utc)
        if item.last_at and item.last_at > now - timedelta(days=days):
            return False
    words = str(text or "").lower().split()
    # Sub-sessions count: "email_manager" finds the chats that delegated to it
    subs = " ".join(f"{s.agent_id} {s.first_prompt}" for s in item.subs)
    haystack = f"{item.session_id} {item.first_prompt} {subs}".lower()
    return all(w in haystack for w in words)


def ago(moment: datetime | None, now: datetime | None = None) -> str:
    if moment is None:
        return "never"
    seconds = ((now or datetime.now(timezone.utc)) - moment).total_seconds()
    for unit, length in (("d", 86400), ("h", 3600), ("min", 60)):
        if seconds >= length:
            return f"{int(seconds // length)} {unit} ago"
    return "just now"


class SessionManagerUI:
    """The Sessions view of the dashboard: `controls` go into the dashboard's
    top bar, `body` into its content area."""

    def __init__(self, api_client: Any, on_open: Callable[[dict[str, Any]], Awaitable[None]]):
        self.api_client = api_client
        self.on_open = on_open
        self.sessions: list[SessionSummary] = []
        self.selected: set[str] = set()
        self.text = ""
        self.kind = "all"
        self.days = 0
        self.show_archived = False
        self.list_box: ui.column | None = None
        self.summary_label: ui.label | None = None
        self.bulk_row: ui.row | None = None

    # --- rendering ---------------------------------------------------------

    def render_controls(self) -> None:
        props = "dense options-dense outlined bg-white"
        ui.input(label="Search", placeholder="name or first message",
                 on_change=lambda e: self._set("text", e.value or "")).props(
            "dense outlined clearable bg-white debounce=300").classes("flex-[2] min-w-[100px]")
        ui.select(KINDS, value=self.kind, label="Kind",
                  on_change=lambda e: self._set("kind", e.value)).props(props).classes("flex-1 min-w-[90px]")
        ui.select(AGES, value=self.days, label="Last use",
                  on_change=lambda e: self._set("days", e.value or 0)).props(props).classes("flex-1 min-w-[120px]")
        ui.checkbox(value=self.show_archived,
                    on_change=lambda e: self._set("show_archived", e.value)).props(
            "dense checked-icon=inventory_2 unchecked-icon=inventory_2 color=primary").classes(
            "flex-none").tooltip("Show archived sessions too")

    def render_body(self) -> None:
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.checkbox(on_change=lambda e: self._select_all(e.value)).props("dense").tooltip(
                "Select all shown sessions")
            self.summary_label = ui.label("").classes("text-xs text-slate-500 flex-1")
            with ui.row().classes("items-center gap-1 no-wrap") as self.bulk_row:
                ui.button("Archive", icon="archive", on_click=lambda: self._archive_selected(True)).props(
                    "flat dense no-caps size=sm color=grey-8")
                ui.button("Restore", icon="unarchive", on_click=lambda: self._archive_selected(False)).props(
                    "flat dense no-caps size=sm color=grey-8")
                ui.button("Delete", icon="delete", on_click=self._delete_selected).props(
                    "flat dense no-caps size=sm color=negative")
        self.list_box = ui.column().classes("w-full gap-0")

    async def refresh(self) -> None:
        sessions, err = await self.api_client.sessions.overview()
        if err:
            ui.notify(f"⚠️ {err}", color="warning")
            return
        self.sessions = sessions
        known = {s.session_id for s in sessions}
        self.selected &= known
        self._render_list()

    def _shown(self) -> list[SessionSummary]:
        return [s for s in self.sessions if matches(s, self.text, self.kind, self.days, self.show_archived)]

    def _render_list(self) -> None:
        if self.list_box is None:
            return
        shown = self._shown()
        now = datetime.now(timezone.utc)
        self.selected &= {s.session_id for s in shown}
        total = sum(s.bytes for s in shown)
        if self.summary_label:
            picked = f" · {len(self.selected)} selected" if self.selected else ""
            self.summary_label.set_text(
                f"{len(shown)} of {len(self.sessions)} sessions · {format_size(total) if total else '0 B'} of files{picked}")
        if self.bulk_row:
            self.bulk_row.set_visibility(bool(self.selected))
        self.list_box.clear()
        with self.list_box:
            if not shown:
                ui.label("No sessions match." if self.sessions else "No sessions yet.").classes(
                    "text-xs text-slate-400 py-2")
            for item in shown:
                self._row(item, now)

    def _row(self, item: SessionSummary, now: datetime) -> None:
        icon, hint = KIND_ICONS.get(item.kind, KIND_ICONS["chat"])
        with ui.column().classes("w-full gap-0 border-b border-slate-100 " + ("opacity-60" if item.archived else "")):
            self._session_line(item, now, icon, hint)
            if item.subs:
                self._sub_sessions(item, now)

    def _sub_sessions(self, item: SessionSummary, now: datetime) -> None:
        """What the session's sub-agents (and loop iterations) were asked and
        did, each openable in the Workbench: for audit, not to chat in."""
        count = len(item.subs)
        with ui.expansion(f"{count} sub-session{'' if count == 1 else 's'}", icon="subdirectory_arrow_right").props(
            "dense header-class='text-[11px] text-slate-500 py-0 min-h-0 pl-9'"
        ).classes("w-full"):
            for sub in item.subs:
                with ui.column().classes("w-full gap-0 pl-12 pr-2 py-1 cursor-pointer hover:bg-slate-50").on(
                    "click", lambda _, sid=sub.session_id: self.on_open({"view": "workbench", "session_id": sid})
                ).tooltip("Open in the Workbench"):
                    with ui.row().classes("items-baseline gap-2 no-wrap"):
                        ui.label(sub.agent_id or "sub-session").classes("text-xs font-medium text-slate-700")
                        ui.label(f"{sub.turns} turn{'' if sub.turns == 1 else 's'} · {ago(sub.last_at, now)}").classes(
                            "text-[11px] text-slate-500")
                        ui.label(sub.session_id.split("/", 1)[-1]).classes("text-[11px] text-slate-400 font-mono")
                    if sub.first_prompt:
                        ui.label(sub.first_prompt).classes("w-full text-[11px] text-slate-400 truncate")

    def _session_line(self, item: SessionSummary, now: datetime, icon: str, hint: str) -> None:
        with ui.row().classes("w-full items-center gap-2 py-1.5 no-wrap"):
            ui.checkbox(value=item.session_id in self.selected,
                        on_change=lambda e, sid=item.session_id: self._toggle(sid, e.value)).props("dense")
            ui.icon(icon, color="grey-6").classes("text-lg flex-none").tooltip(hint)
            with ui.column().classes("flex-1 min-w-0 gap-0 overflow-hidden cursor-pointer").on(
                "click", lambda _, sid=item.session_id: self.on_open({"view": "workbench", "session_id": sid})
            ).tooltip("Open in the Workbench"):
                with ui.row().classes("items-center gap-1.5 no-wrap"):
                    ui.label(item.session_id).classes("text-sm font-medium text-slate-800 truncate")
                    if item.running:
                        ui.badge("running", color="primary").props("rounded")
                    if item.archived:
                        ui.badge("archived", color="grey-6").props("rounded")
                facts = [f"{item.turns} turn{'' if item.turns == 1 else 's'}"]
                if item.sub_sessions:
                    facts.append(f"{item.sub_sessions} sub-session{'' if item.sub_sessions == 1 else 's'}")
                if item.files:
                    facts.append(f"{item.files} file{'' if item.files == 1 else 's'}, {format_size(item.bytes)}")
                facts.append(f"last used {ago(item.last_at, now)}")
                ui.label(" · ".join(facts)).classes("text-[11px] text-slate-500")
                if item.first_prompt:
                    ui.label(item.first_prompt).classes("w-full text-[11px] text-slate-400 truncate")
            ui.button(icon="download", on_click=lambda _, i=item: session_download.download_session(
                self.api_client, i.session_id, [sub.session_id for sub in i.subs])
            ).props("flat round dense size=sm color=grey-7").tooltip(
                "Download as JSON: every turn with its steps and telemetry, its sub-sessions included")
            if item.archived:
                ui.button(icon="unarchive", on_click=lambda _, sid=item.session_id: self._archive([sid], False)).props(
                    "flat round dense size=sm color=grey-7").tooltip("Restore: back in the session selectors")
            else:
                ui.button(icon="archive", on_click=lambda _, sid=item.session_id: self._archive([sid], True)).props(
                    "flat round dense size=sm color=grey-7").tooltip(
                    "Archive: kept whole, but out of the session selectors")
            ui.button(icon="delete", on_click=lambda _, i=item: self._delete([i])).props(
                "flat round dense size=sm color=red").tooltip("Delete the session: history and work folder")

    # --- actions -----------------------------------------------------------

    def _set(self, name: str, value: Any) -> None:
        setattr(self, name, value)
        self._render_list()

    def _toggle(self, session_id: str, on: bool) -> None:
        (self.selected.add if on else self.selected.discard)(session_id)
        self._render_list()

    def _select_all(self, on: bool) -> None:
        self.selected = {s.session_id for s in self._shown()} if on else set()
        self._render_list()

    async def _archive_selected(self, archived: bool) -> None:
        await self._archive(sorted(self.selected), archived)

    async def _archive(self, session_ids: list[str], archived: bool) -> None:
        errors = [err for sid in session_ids if (err := await self.api_client.sessions.set_archived(sid, archived))]
        if errors:
            ui.notify(f"⚠️ {errors[0]}", color="negative")
        else:
            verb = "Archived" if archived else "Restored"
            ui.notify(f"{verb} {len(session_ids)} session{'' if len(session_ids) == 1 else 's'}.", color="positive")
        self.selected -= set(session_ids)
        await self.refresh()

    async def _delete_selected(self) -> None:
        await self._delete([s for s in self.sessions if s.session_id in self.selected])

    async def _delete(self, items: list[SessionSummary]) -> None:
        if not items:
            return
        running = [i.session_id for i in items if i.running]
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            title = f"Delete '{items[0].session_id}'?" if len(items) == 1 else f"Delete {len(items)} sessions?"
            ui.label(title).classes("text-sm font-bold")
            files = sum(i.files for i in items)
            ui.label(
                f"{sum(i.turns for i in items)} turns and {files} file{'' if files == 1 else 's'} in the work "
                "folders are deleted; facts in the project memory stay. Archiving keeps them instead."
            ).classes("text-xs text-slate-500")
            if running:
                ui.label(f"Skipped, a job runs in them: {', '.join(running)}").classes("text-xs text-amber-700")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        deleted, kept, errors = 0, [], []
        for item in items:
            if item.running:
                continue
            left, err = await self.api_client.sessions.clear_history(item.session_id)
            if err:
                errors.append(err)
            else:
                deleted += 1
                kept += left
        message = f"Deleted {deleted} session{'' if deleted == 1 else 's'}."
        if kept:
            message += f" {len(kept)} file(s) could not be deleted (open in another program?): {', '.join(kept[:3])}"
        ui.notify(message, color="warning" if kept or errors else "positive", multi_line=True)
        if errors:
            ui.notify(f"⚠️ {errors[0]}", color="negative")
        self.selected -= {i.session_id for i in items}
        await self.refresh()
