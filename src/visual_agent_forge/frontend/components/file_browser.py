"""
Visual Agent Forge - File Browser
=================================
The project's work and knowledge files in the inspector, for working with
the browser alone (e.g. through an SSH tunnel, without the machine's own
file manager): folders to walk through, a preview (PDF pages and images,
Markdown, text, CSV as a table), download, upload, new folder, delete.

Areas: the work folder (every session's folder, a flow run's too) and
knowledge/. Paths are relative to the area, as /api/v1/files takes them.
Deleting a knowledge file takes it out of the index as well.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.file_preview import FilePreview
from visual_agent_forge.schemas.files import FileEntry
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES

AREAS = {"workbench": "Work files", "knowledge": "Knowledge"}
IMAGE_PREVIEW = {".pdf", ".png", ".jpg", ".jpeg", ".svg"}
TEXT_PREVIEW = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log", ".py", ".typ", ".html",
                ".htm", ".xml", ".ini", ".toml", ".eml"}
MAX_TEXT_BYTES = 400_000  # larger text files: download instead
MAX_TABLE_ROWS = 200
ICONS = {".pdf": "picture_as_pdf", ".png": "image", ".jpg": "image", ".jpeg": "image", ".svg": "image",
         ".csv": "table_chart", ".tsv": "table_chart", ".xlsx": "table_chart", ".xls": "table_chart",
         ".ods": "table_chart", ".md": "article", ".txt": "article", ".docx": "description",
         ".odt": "description", ".pptx": "slideshow", ".odp": "slideshow", ".json": "data_object",
         ".eml": "mail", ".zip": "folder_zip"}


def suffix(name: str) -> str:
    return ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""


def size_text(entry: FileEntry) -> str:
    if entry.is_dir:
        return f"{entry.size} item{'s' if entry.size != 1 else ''}"
    size = float(entry.size)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def when_text(moment: datetime | None, now: datetime | None = None) -> str:
    if moment is None:
        return ""
    now = now or datetime.now(timezone.utc)
    seconds = (now - moment).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return moment.astimezone().strftime("%d.%m.%Y")


def csv_rows(text: str) -> list[list[str]]:
    """The rows of a CSV or TSV text (the delimiter is guessed: ; , or tab)."""
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)][: MAX_TABLE_ROWS + 1]


class FileBrowser:
    """One browser in the inspector; its area and folder are its state."""

    def __init__(self, container: ui.column, api_client: Any, area: str = "workbench", path: str = "") -> None:
        self.container = container
        self.api_client = api_client
        self.area = area if area in AREAS else "workbench"
        self.path = path.strip("/")
        self.list_box: ui.column | None = None

    # --- layout ------------------------------------------------------------------

    async def render(self) -> None:
        self.container.clear()
        with self.container:
            with ui.row().classes(
                "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px] no-wrap"
            ):
                with ui.row().classes("items-center gap-2 min-w-0 no-wrap"):
                    ui.label("FILES").classes("text-xs font-bold text-slate-400 tracking-wider")
                    ui.toggle(AREAS, value=self.area, on_change=lambda e: self._switch_area(e.value)).props(
                        "dense no-caps toggle-color=primary size=sm")
                ui.button(icon="close", on_click=lambda: self.container.set_visibility(False)).props(
                    "flat round dense color=grey-7").tooltip("Close panel")
            self.list_box = ui.column().classes("w-full flex-1 overflow-y-auto gap-1 no-wrap")
        await self.show_folder(self.path)

    async def _switch_area(self, area: str) -> None:
        self.area = area
        await self.show_folder("")

    async def show_folder(self, path: str) -> None:
        self.path = path.strip("/")
        listing, err = await self.api_client.files.list_folder(self.area, self.path)
        if self.list_box is None:
            return
        self.list_box.clear()
        with self.list_box:
            self._breadcrumb()
            self._toolbar()
            if err or listing is None:
                ui.label(err or "Could not list the folder.").classes("text-xs text-rose-700")
                return
            if not listing.exists:
                ui.label("This folder does not exist yet: nothing was saved here so far.").classes(
                    "text-xs text-slate-500 p-2")
                return
            if not listing.entries:
                ui.label("Empty folder.").classes("text-xs text-slate-500 p-2")
            for entry in listing.entries:
                self._entry_row(entry)

    def _breadcrumb(self) -> None:
        with ui.row().classes("w-full items-center gap-0 flex-wrap text-xs"):
            ui.button(f"{self.area}/", on_click=lambda: self.show_folder("")).props(
                "flat dense no-caps size=sm color=primary")
            parts = self.path.split("/") if self.path else []
            for index, part in enumerate(parts):
                target = "/".join(parts[: index + 1])
                ui.icon("chevron_right").classes("text-slate-400")
                ui.button(part, on_click=lambda t=target: self.show_folder(t)).props(
                    "flat dense no-caps size=sm color=primary")

    def _toolbar(self) -> None:
        with ui.row().classes("w-full items-center gap-1 no-wrap pb-1 border-b border-slate-100"):
            if self.path:
                parent = self.path.rsplit("/", 1)[0] if "/" in self.path else ""
                ui.button(icon="arrow_upward", on_click=lambda: self.show_folder(parent)).props(
                    "flat round dense size=sm").tooltip("Up one folder")
            ui.button(icon="upload", on_click=self._upload_dialog).props("flat round dense size=sm color=primary"
                                                                          ).tooltip("Upload files here")
            ui.button(icon="create_new_folder", on_click=self._new_folder_dialog).props(
                "flat round dense size=sm color=primary").tooltip("New folder here")
            ui.button(icon="refresh", on_click=lambda: self.show_folder(self.path)).props(
                "flat round dense size=sm").tooltip("Reload")

    def _entry_row(self, entry: FileEntry) -> None:
        icon = "folder" if entry.is_dir else ICONS.get(suffix(entry.name), "insert_drive_file")
        with ui.row().classes(
            "w-full items-center gap-2 no-wrap px-1 py-1 rounded hover:bg-slate-50 cursor-pointer"
        ) as row:
            ui.icon(icon, color="amber-7" if entry.is_dir else "grey-7").classes("text-lg flex-none")
            with ui.column().classes("gap-0 min-w-0 flex-1"):
                ui.label(entry.name).classes("text-xs text-slate-800 truncate")
                ui.label(f"{size_text(entry)} · {when_text(entry.modified_at)}").classes(
                    "text-[10px] text-slate-400")
            with ui.row().classes("gap-0 no-wrap flex-none").on("click.stop", lambda: None):
                if not entry.is_dir:
                    if self.area == "workbench" and suffix(entry.name) in SUPPORTED_SUFFIXES:
                        ui.button(icon="library_add", on_click=lambda e=entry: self._to_knowledge_dialog(e)).props(
                            "flat round dense size=sm color=teal").tooltip("Add to the knowledge base")
                    ui.button(icon="download", on_click=lambda e=entry: self._download(e)).props(
                        "flat round dense size=sm").tooltip("Download")
                ui.button(icon="delete", on_click=lambda e=entry: self._delete_dialog(e)).props(
                    "flat round dense size=sm color=negative").tooltip("Delete")
        if entry.is_dir:
            row.on("click", lambda e=entry: self.show_folder(e.path))
        else:
            row.on("click", lambda e=entry: self.open_file(e.path))

    # --- files -------------------------------------------------------------------

    async def open_file(self, path: str) -> None:
        kind = suffix(path)
        if kind in IMAGE_PREVIEW:
            await FilePreview(self.container, self.api_client, self.area, path,
                              on_back=self.render, back_label="Back to the files").render()
            return
        self.container.clear()
        with self.container:
            with ui.row().classes(
                "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px] no-wrap"
            ):
                with ui.row().classes("items-center gap-2 min-w-0 no-wrap"):
                    ui.label("FILE").classes("text-xs font-bold text-slate-400 tracking-wider")
                    ui.label(f"{self.area}/{path}").classes("text-[10px] font-mono text-slate-400 truncate")
                with ui.row().classes("items-center gap-0 no-wrap"):
                    ui.button(icon="download", on_click=lambda: self._download_path(path)).props(
                        "flat round dense color=primary").tooltip("Download")
                    ui.button(icon="close", on_click=self.render).props(
                        "flat round dense color=grey-7").tooltip("Back to the files")
            body = ui.column().classes("w-full flex-1 overflow-y-auto gap-2 no-wrap")
        with body:
            if kind not in TEXT_PREVIEW:
                ui.label("No preview for this kind of file; download it to open it.").classes(
                    "text-xs text-slate-500")
                return
            content, err = await self.api_client.files.download_file(self.area, path)
            if err or content is None:
                ui.label(err or "Could not load the file.").classes("text-xs text-rose-700")
                return
            if len(content) > MAX_TEXT_BYTES:
                ui.label(f"Too large to show here ({len(content) // 1024} KB); download it.").classes(
                    "text-xs text-slate-500")
                return
            text = content.decode("utf-8", errors="replace")
            if kind == ".md":
                ui.markdown(text).classes("w-full text-sm break-words")
            elif kind in (".csv", ".tsv"):
                rows = csv_rows(text)
                if rows:
                    header, data = rows[0], rows[1:]
                    columns = [{"name": str(i), "label": h or f"#{i + 1}", "field": str(i), "align": "left"}
                               for i, h in enumerate(header)]
                    ui.table(columns=columns, rows=[{str(i): v for i, v in enumerate(r)} for r in data[:MAX_TABLE_ROWS]],
                             row_key="0").props("dense flat bordered").classes("w-full text-xs")
                    if len(data) > MAX_TABLE_ROWS:
                        ui.label(f"First {MAX_TABLE_ROWS} rows shown.").classes("text-[10px] text-slate-400")
            else:
                ui.code(text).classes("w-full text-xs")

    async def _download(self, entry: FileEntry) -> None:
        await self._download_path(entry.path)

    async def _download_path(self, path: str) -> None:
        content, err = await self.api_client.files.download_file(self.area, path)
        if err or content is None:
            ui.notify(f"⚠️ {err}", color="negative")
            return
        ui.download.content(content, path.rsplit("/", 1)[-1])

    async def _upload_dialog(self) -> None:
        uploaded = []
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[420px] max-w-full"):
            ui.label(f"Upload to {self.area}/{self.path}").classes("text-sm font-bold")
            if self.area == "knowledge":
                ui.label("Update the index in Knowledge afterwards to search the new files.").classes(
                    "text-xs text-slate-500")

            async def handle(e: Any) -> None:
                content = await e.file.read()
                result, err = await self.api_client.files.upload_file(
                    self.area, e.file.name, content, sub_path=self.path or None, timeout=120.0)
                if err or result is None:
                    ui.notify(f"{e.file.name}: {err}", color="negative")
                    return
                uploaded.append(e.file.name)

            ui.upload(multiple=True, auto_upload=True, on_upload=handle,
                      label="Drop files here or click +").props("flat bordered").classes("w-full")
            with ui.row().classes("w-full justify-end"):
                ui.button("Done", on_click=lambda: dialog.submit(True)).props("color=primary")
        await dialog
        dialog.delete()
        if uploaded:
            await self.show_folder(self.path)

    async def _to_knowledge_dialog(self, entry: FileEntry) -> None:
        status, _ = await self.api_client.knowledge.status("")
        folders = [""] + [f.path for f in (status.folder_infos if status else []) if f.path]
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[420px] max-w-full"):
            ui.label(f"Add {entry.name} to the knowledge base").classes("text-sm font-bold")
            ui.label("A copy goes into knowledge/ and is indexed in the background; then agents find it "
                     "by search. The work file stays where it is.").classes("text-xs text-slate-500")
            folder = ui.select({f: f"knowledge/{f}" for f in folders}, value="", label="Folder").props(
                "dense outlined options-dense").classes("w-full")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Add", on_click=lambda: dialog.submit(folder.value or "")).props("color=primary")
        target = await dialog
        dialog.delete()
        if target is None:
            return
        result, err = await self.api_client.knowledge.add_work_file(entry.path, target)
        if err or result is None:
            ui.notify(err, color="negative")
            return
        later = "indexed in the background" if result.indexing else "indexed right after the running index update"
        ui.notify(f"Added as knowledge/{result.path}, {later}.", color="positive")

    async def _new_folder_dialog(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[320px]"):
            ui.label(f"New folder in {self.area}/{self.path}").classes("text-sm font-bold")
            name = ui.input("Folder name").props("dense outlined autofocus")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        wanted = await dialog
        dialog.delete()
        if not (wanted or "").strip():
            return
        path = f"{self.path}/{wanted.strip()}" if self.path else wanted.strip()
        created, err = await self.api_client.files.create_folder(self.area, path)
        if err:
            ui.notify(err, color="negative")
            return
        await self.show_folder(created or path)

    async def _delete_dialog(self, entry: FileEntry) -> None:
        what = f"the folder {entry.name} with everything in it" if entry.is_dir else entry.name
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            ui.label(f"Delete {what}?").classes("text-sm font-bold")
            if self.area == "knowledge":
                ui.label("It also leaves the search index.").classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        if entry.is_dir:
            _, err = await self.api_client.files.delete_folder(self.area, entry.path)
        else:
            _, err = await self.api_client.files.delete_file(self.area, entry.path)
        if err:
            ui.notify(err, color="negative")
            return
        await self.show_folder(self.path)
