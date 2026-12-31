"""
Visual Agent Forge - Knowledge view
===================================
The project's knowledge base (files in knowledge/, indexed for the agents'
knowledge_search tool):

- Files: every file of a folder with its index status, upload and delete,
  web pages added by URL (kept as Markdown with their headings; Wikipedia
  with its tables), (re)indexing with progress. The folder selector in the top bar chooses
  the folder the list, indexing and search work on (with new and delete
  folder); the chunks of a file open in the inspector column.
- Search: the same hybrid search the agents use, with the rank of both
  halves (meaning/vector and keywords/full text) per hit, to see why a
  chunk was found or not.
"""

from __future__ import annotations

import time
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.dashboard import ago, plural, size
from visual_agent_forge.frontend.components.definition_files import add_button, delete_button
from visual_agent_forge.frontend.components.knowledge_move_ui import MOVABLE, move_dialog
from visual_agent_forge.frontend.components.knowledge_placeholders_ui import placeholder_row
from visual_agent_forge.schemas.knowledge import (
    SUPPORTED_SUFFIXES,
    WEB_FOLDER,
    FileChunks,
    FolderInfo,
    KnowledgeFileInfo,
    KnowledgeStatus,
    SearchHit,
)

STATUS_STYLE: dict[str, tuple[str, str]] = {
    # status: (label, badge color)
    "indexed": ("indexed", "positive"),
    "queued": ("queued", "blue-grey-5"),
    "changed": ("changed", "warning"),
    "not_indexed": ("not indexed", "grey-6"),
    "failed": ("failed", "negative"),
    "unsupported": ("not supported", "grey-5"),
    "outside": ("link outside", "grey-5"),
    "missing": ("file deleted", "grey-7"),
}
STATUS_HELP = {
    "queued": "The rebuild running now has not reached this file yet.",
    "changed": "The file, or how VAF cuts files into chunks, changed after it was indexed; updating the index "
               "(🔍) indexes it again.",
    "not_indexed": "Not in the index yet; updating the index (🔍) adds it.",
    "unsupported": f"Only {', '.join(SUPPORTED_SUFFIXES)} files are indexed (old .doc/.ppt files: save them as .docx/.pptx).",
    "outside": "A link to a file outside knowledge/: not indexed, as no tool reads past the project's folders. "
               "Copy the file in instead.",
    "missing": "Still in the index, but the file is gone; updating the index (🔍) removes it.",
}
LIMITS = {5: "5 hits", 10: "10 hits", 20: "20 hits"}
RERANK_CHOICES = {"off": "No rerank", "model": "Rerank: model", "decision": "Rerank: decision",
                  "reranker": "Rerank: reranker"}
POLL_RUNNING = 1.0
POLL_IDLE = 10.0
SNIPPET = 320


def approx_tokens(text: str) -> int:
    # Rough rule for the embeddings tokenizer (about 4 characters per token)
    return max(1, round(len(text) / 4))


def folder_label(info: FolderInfo) -> str:
    label = f"{breadcrumb(info.path)} · {plural(info.files, 'file')}"
    label += f" · {info.pending} to index" if info.pending else ""
    return label + (f" · {info.not_loaded} not loaded" if info.not_loaded else "")


def folder_options(infos: list[FolderInfo]) -> dict[str, str]:
    """Selector options: knowledge/ and every sub-folder with its files."""
    options = {info.path: folder_label(info) for info in sorted(infos, key=lambda i: i.path)}
    return options or {"": breadcrumb("")}


def breadcrumb(folder: str) -> str:
    return "knowledge/" + (f"{folder}/" if folder else "")


def short_path(path: str, folder: str) -> str:
    """The path below the selected folder."""
    prefix = f"{folder}/" if folder else ""
    return path[len(prefix):] if prefix and path.startswith(prefix) else path


def score_line(hit: SearchHit) -> str:
    parts = []
    if hit.rank_before is not None:
        judged = f"rerank {hit.rerank_score:g}/10" if hit.rerank_score is not None else "rerank: –"
        parts.append(f"{judged} (was #{hit.rank_before})")
    parts.append(f"score {hit.rrf_score:.4f}")
    parts.append(
        f"meaning #{hit.rank_vec} (distance {hit.distance:.3f})" if hit.rank_vec is not None
        else "meaning: –"
    )
    parts.append(f"keywords #{hit.rank_fts}" if hit.rank_fts is not None else "keywords: –")
    return " · ".join(parts)


def ingestion_summary(state: Any) -> str:
    text = (f"{state.indexed} indexed · {state.skipped} unchanged · {state.removed} removed"
            f" · {len(state.errors)} failed")
    return f"knowledge/{state.folder}: {text}"


class KnowledgeUI:
    def __init__(self, api_client: Any, side: ui.column | None = None):
        self.api_client = api_client
        self.side = side
        self.folder = ""
        self.mode = "files"
        self.status_filter: str | None = None
        # Files ticked to move together (paths of the folder shown)
        self.selected: set[str] = set()
        self.status: KnowledgeStatus | None = None
        self._last_json: str | None = None
        self._was_running = False
        self._loading = False
        self.open_file: str | None = None
        self.open_chunk: int | None = None

        self.folder_select: ui.select | None = None
        self.progress_box: ui.column | None = None
        self.files_box: ui.column | None = None
        self.search_box: ui.column | None = None
        self.results_box: ui.column | None = None
        self.summary_box: ui.row | None = None
        self.list_box: ui.column | None = None
        self.chunks_box: ui.column | None = None
        self.query_input: ui.input | None = None
        self.limit_select: ui.select | None = None
        self.rerank_select: ui.select | None = None
        self.search_info: ui.label | None = None
        self.timer: ui.timer | None = None

    # --- lifecycle ---------------------------------------------------------

    def render(self) -> None:
        with ui.column().classes("w-full h-full p-0 gap-2 items-stretch no-wrap"):
            with ui.row().classes(
                "w-full items-center gap-2 bg-slate-100 p-2 rounded-lg border border-slate-200 "
                "shadow-xs no-wrap flex-none"
            ):
                ui.toggle({"files": "Files", "search": "Search"}, value=self.mode,
                          on_change=self._on_mode).props("dense no-caps toggle-color=primary").classes("flex-none")
                # Not bound to the selected folder: rebuilds the whole index
                ui.button(icon="construction", on_click=self._confirm_rebuild).props(
                    "flat round dense color=grey-7"
                ).tooltip("Rebuild the whole index: every file of knowledge/ again")
                self.folder_select = ui.select(
                    {"": breadcrumb("")}, value=self.folder, label="Folder", on_change=self._on_folder
                ).props("dense options-dense outlined bg-white").classes("flex-1 min-w-[220px]")
                with self.folder_select.add_slot("append"):
                    delete_button(None, "Delete the selected folder with its files").on(
                        "click.stop", self._delete_folder_dialog
                    )
                    add_button("New folder in the selected one").on("click.stop", self._new_folder_dialog)
                    ui.button(icon="upload_file").props("flat round dense size=sm color=primary").tooltip(
                        "Upload files into this folder"
                    ).on("click.stop", self._upload_dialog)
                    ui.button(icon="travel_explore").props("flat round dense size=sm color=primary").tooltip(
                        "Add a web page: kept as Markdown with its headings, Wikipedia with tables and infobox"
                    ).on("click.stop", self._web_page_dialog)
                    # Not an arrow icon: 'refresh' next to it only reloads the view
                    ui.button(icon="manage_search").props("flat round dense size=sm color=primary").tooltip(
                        "Update index: index new and changed files of the folder, remove deleted ones"
                    ).on("click.stop", lambda: self.start_indexing(False))
                ui.button(icon="refresh", on_click=lambda: self.refresh(force=True)).props(
                    "flat round dense color=grey-7"
                ).tooltip("Reload")

            with ui.column().classes(
                "w-full flex-1 overflow-y-auto p-3 bg-slate-50 border border-slate-200 rounded-lg "
                "gap-3 items-stretch no-wrap"
            ):
                self.progress_box = ui.column().classes("w-full gap-1")
                self.files_box = ui.column().classes("w-full gap-2 items-stretch")
                with self.files_box:
                    self.summary_box = ui.row().classes("w-full gap-1 items-center")
                    with ui.card().classes("w-full p-2 gap-0 shadow-xs"):
                        self.list_box = ui.column().classes("w-full gap-0")
                self.search_box = ui.column().classes("w-full gap-2 items-stretch")
                with self.search_box:
                    with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
                        with ui.row().classes("w-full items-center gap-2 no-wrap"):
                            self.query_input = ui.input(
                                placeholder="Ask like an agent would, e.g. 'What are the payment terms?'"
                            ).props("dense outlined clearable").classes("flex-1").on(
                                "keydown.enter", self.search
                            )
                            self.limit_select = ui.select(LIMITS, value=5).props(
                                "dense options-dense outlined"
                            ).classes("w-28")
                            self.rerank_select = ui.select(
                                RERANK_CHOICES, value="off"
                            ).props("dense options-dense outlined").classes("w-44 text-xs").tooltip(
                                "Experimental, costs seconds. Rerank: model - the chat model (VAF_RERANK_MODEL, "
                                "else the default model) scores the best candidates (VAF_RERANK_CANDIDATES, 10) 0-10. Rerank: decision - "
                                "System One (VAF_DECISION_MODEL) answers 'does it answer the question?' per "
                                "candidate; the score is the probability of yes (9.4 = 94 %). Rerank: reranker - a "
                                "dedicated reranking model (VAF_RERANKER_MODEL), the probability of yes per candidate."
                            )
                            ui.button(icon="search", on_click=self.search).props("color=primary dense")
                        ui.label(
                            "The same hybrid search as the knowledge_search tool, in the selected folder: "
                            "'meaning' is the rank by embeddings, 'keywords' the full-text rank (BM25); "
                            "the score combines both. With Rerank, 'was #n' is a hit's place before."
                        ).classes("text-xs text-slate-500")
                        self.search_info = ui.label("").classes("text-xs text-slate-500")
                    self.results_box = ui.column().classes("w-full gap-2 items-stretch")

        if self.side is not None:
            with self.side:
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.icon("segment", color="primary").classes("text-xl")
                    ui.label("CHUNKS").classes("text-xs font-bold text-slate-600")
                self.chunks_box = ui.column().classes("w-full flex-1 overflow-y-auto gap-2 items-stretch no-wrap")
                with self.chunks_box:
                    ui.label(
                        "Click a file or a search hit to see how it was split into chunks."
                    ).classes("text-xs text-slate-400")

        self._apply_mode()
        self.timer = ui.timer(POLL_IDLE, self.refresh)

    async def initialize(self) -> None:
        await self.refresh(force=True)

    def dispose(self) -> None:
        """Nothing process-wide to release; the timer goes with the elements."""

    # --- data --------------------------------------------------------------

    async def refresh(self, force: bool = False) -> None:
        if self._loading or self.list_box is None:
            return
        self._loading = True
        try:
            status, err = await self.api_client.knowledge.status(self.folder)
        finally:
            self._loading = False
        if err or status is None:
            if force:
                ui.notify(f"Knowledge: {err}", color="warning")
            if err and "does not exist" in err and self.folder:
                await self.select_folder("")  # the folder was deleted meanwhile
            return
        running = bool(status.ingestion and status.ingestion.running)
        if self.timer:
            self.timer.interval = POLL_RUNNING if running else POLL_IDLE
        if self._was_running and not running and status.ingestion:
            ui.notify(ingestion_summary(status.ingestion),
                      color="negative" if status.ingestion.errors else "positive")
            if self.open_file:
                await self.show_chunks(self.open_file, self.open_chunk)
        self._was_running = running
        as_json = status.model_dump_json()
        if not force and as_json == self._last_json:
            return
        self._last_json = as_json
        if self.status is None and self.rerank_select is not None and status.rerank in RERANK_CHOICES:
            # The agents' setting as the preset, once; the choice is free afterwards
            self.rerank_select.value = status.rerank
        self.status = status
        self._render_folders()
        self._render_progress()
        self._render_files()

    async def _on_folder(self, e: Any) -> None:
        await self.select_folder(e.value or "")

    async def select_folder(self, folder: str) -> None:
        if folder == self.folder:
            return
        self.folder = folder
        self.status_filter = None
        self.selected.clear()
        if self.folder_select and self.folder_select.value != folder:
            if folder not in self.folder_select.options:  # e.g. a new folder
                self.folder_select.set_options({**self.folder_select.options, folder: breadcrumb(folder)})
            self.folder_select.set_value(folder)
        await self.refresh(force=True)

    def _on_mode(self, e: Any) -> None:
        self.mode = e.value or "files"
        self._apply_mode()

    def _apply_mode(self) -> None:
        if self.files_box and self.search_box:
            self.files_box.set_visibility(self.mode == "files")
            self.search_box.set_visibility(self.mode == "search")

    async def start_indexing(self, force: bool, folder: str | None = None) -> None:
        """`folder` None: the selected one."""
        target = self.folder if folder is None else folder
        state, err = await self.api_client.knowledge.index(target, force=force)
        if err:
            ui.notify(err, color="warning")
            return
        self._was_running = True
        ui.notify(f"Indexing knowledge/{state.folder} …", color="info")
        await self.refresh(force=True)

    async def _confirm_rebuild(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            ui.label("Rebuild the whole index?").classes("text-sm font-bold")
            ui.label(
                "Every file of knowledge/ (all folders) is converted, chunked and embedded again, "
                "also the unchanged ones. Needed after changing the embeddings model (a changed chunk "
                "setting only needs an update); takes a while for many files."
            ).classes("text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Rebuild", icon="construction", on_click=lambda: dialog.submit(True)).props(
                    "color=primary"
                )
        confirmed = await dialog
        dialog.delete()
        if confirmed:
            await self.start_indexing(True, folder="")

    # --- files and folders ---------------------------------------------------

    async def _upload_dialog(self) -> None:
        saved: list[str] = []
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[460px] max-w-full"):
            ui.label(f"Upload to {breadcrumb(self.folder)}").classes("text-sm font-bold")
            ui.label(
                f"Indexed are {', '.join(SUPPORTED_SUFFIXES)}; other files are kept but not searched. "
                "A file of the same name is replaced, unless it came from a URL: then both stay and "
                "this one gets a free name."
            ).classes("text-xs text-slate-500")
            # Optional, but a source is worth keeping: the search hits, a
            # dossier's references and the bibliography name it
            source = ui.input("Source URL (optional)", placeholder="https://… where the file came from").props(
                "dense outlined clearable").classes("w-full")
            ui.label("Goes with the next file you upload, then the field is empty again.").classes(
                "text-xs text-slate-500 -mt-2")

            async def handle(e: Any) -> None:
                content = await e.file.read()
                url = (source.value or "").strip() or None
                result, err = await self.api_client.files.upload_file(
                    "knowledge", e.file.name, content, sub_path=self.folder or None, timeout=120.0,
                    source_url=url)
                if err or result is None:
                    ui.notify(f"{e.file.name}: {err}", color="negative", multi_line=True)
                    return
                path = result["relative_path"].split("/", 1)[-1]  # below knowledge/
                saved.append(path)
                note = " (replaced)" if result.get("replaced") else ""
                if result.get("beside"):
                    note = f" ({result['beside'].split('/', 1)[-1]}, from another source, stays)"
                if url:
                    note += f" · source {url}"
                    source.value = ""
                with done_box:
                    ui.label(f"✔ {path}{note}").classes("text-xs text-slate-700 break-all")

            ui.upload(multiple=True, auto_upload=True, on_upload=handle,
                      label="Drop files here or click +").props("flat bordered").classes("w-full")
            done_box = ui.column().classes("w-full gap-0 max-h-40 overflow-y-auto")
            index_after = ui.checkbox("Update the index afterwards", value=True)
            with ui.row().classes("w-full justify-end"):
                ui.button("Done", on_click=lambda: dialog.submit(True)).props("color=primary")
        await dialog
        dialog.delete()
        if saved:
            await self.refresh(force=True)
            if index_after.value:
                await self.start_indexing(False)

    async def _web_page_dialog(self) -> None:
        # Into the selected folder; from the top level into web/, apart from the documents
        folder = self.folder or WEB_FOLDER
        added: list[str] = []
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[520px] max-w-full"):
            ui.label(f"Add a web page to {breadcrumb(folder)}").classes("text-sm font-bold")
            ui.label(
                "The page is kept as a Markdown file with its headings (every chunk knows its section), "
                "without menus and link URLs, and indexed. Wikipedia articles come with their tables and "
                "infobox. The same page again replaces its file."
            ).classes("text-xs text-slate-500")
            url = ui.input("URL", placeholder="https://de.wikipedia.org/wiki/Apollo_11").props(
                "dense outlined autofocus clearable").classes("w-full")
            done_box = ui.column().classes("w-full gap-0 max-h-40 overflow-y-auto")

            async def add() -> None:
                if not (url.value or "").strip():
                    return
                button.props("loading")
                result, err = await self.api_client.knowledge.add_web_page(url.value.strip(), folder)
                button.props(remove="loading")
                if err or result is None:
                    ui.notify(err, color="negative", multi_line=True)
                    return
                added.append(result.path)
                note = " (replaced)" if result.replaced else ""
                with done_box:
                    size = f", {result.characters:,} characters" if result.characters else " (a PDF, read when indexed)"
                    ui.label(f"✔ {result.title} → {result.path}{note}{size}").classes(
                        "text-xs text-slate-700")
                url.value = ""

            url.on("keydown.enter", add)
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Done", on_click=lambda: dialog.submit(True)).props("flat")
                button = ui.button("Add", icon="travel_explore", on_click=add).props("color=primary")
        await dialog
        dialog.delete()
        if added:
            self._was_running = True
            await self.refresh(force=True)

    async def _delete_file_dialog(self, info: KnowledgeFileInfo) -> None:
        gone = info.status == "missing"
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            ui.label(f"{'Remove' if gone else 'Delete'} {info.path}?").classes("text-sm font-bold")
            ui.label(
                "The file is already gone; its chunks leave the index." if gone else
                "The file is deleted from the knowledge folder and its chunks leave the index. "
                "It stays in the project's git history if it was committed."
            ).classes("text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", icon="delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        _, err = await self.api_client.files.delete_file("knowledge", info.path)
        if err:
            ui.notify(err, color="negative")
            return
        ui.notify(f"Deleted {info.path}.", color="positive")
        if self.open_file == info.path:
            self.open_file = None
            if self.chunks_box:
                self.chunks_box.clear()
        await self.refresh(force=True)

    async def _new_folder_dialog(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[340px]"):
            ui.label(f"New folder in {breadcrumb(self.folder)}").classes("text-sm font-bold")
            name = ui.input("Name", placeholder="e.g. contracts").props("dense outlined autofocus").on(
                "keydown.enter", lambda: dialog.submit(name.value)
            )
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        value = await dialog
        dialog.delete()
        value = (value or "").strip().strip("/")
        if not value:
            return
        path, err = await self.api_client.files.create_folder(
            "knowledge", f"{self.folder}/{value}" if self.folder else value
        )
        if err:
            ui.notify(err, color="negative")
            return
        await self.select_folder(path)

    async def _delete_folder_dialog(self) -> None:
        if not self.folder:
            ui.notify("Select a sub-folder first; knowledge/ itself stays.", color="info")
            return
        count = self.status.counts.files if self.status else 0
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            ui.label(f"Delete {breadcrumb(self.folder)}?").classes("text-sm font-bold")
            ui.label(
                f"The folder with its sub-folders and {plural(count, 'file')} is deleted and "
                "leaves the index."
            ).classes("text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete folder", icon="folder_delete", on_click=lambda: dialog.submit(True)).props(
                    "color=negative"
                )
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        folder = self.folder
        _, err = await self.api_client.files.delete_folder("knowledge", folder)
        if err:
            ui.notify(err, color="negative")
            return
        ui.notify(f"Deleted {breadcrumb(folder)}.", color="positive")
        parent = folder.rsplit("/", 1)[0] if "/" in folder else ""
        await self.select_folder(parent)

    async def search(self) -> None:
        query = (self.query_input.value or "").strip() if self.query_input else ""
        if not query:
            return
        mode = (self.rerank_select.value if self.rerank_select else None) or "off"
        rerank = mode != "off"
        if self.search_info:
            self.search_info.set_text("Searching and reranking…" if rerank else "Searching…")
        started = time.monotonic()
        hits, err = await self.api_client.knowledge.search(
            query, sub_path=self.folder or None, limit=int(self.limit_select.value or 5), rerank=rerank,
            rerank_with=mode if rerank else "model",
        )
        if self.search_info:
            took = f"{time.monotonic() - started:.1f} s"
            done = f" (reranked: {mode})" if rerank and not err else ""
            self.search_info.set_text(f"{len(hits or [])} hits in {took}{done}")
        self.results_box.clear()
        with self.results_box:
            if err:
                ui.label(err).classes("text-xs text-rose-600")
                return
            if not hits:
                ui.label("Nothing found. Is the folder indexed?").classes("text-xs text-slate-500")
                return
            for position, hit in enumerate(hits, 1):
                self._hit_card(position, hit)

    async def show_chunks(self, path: str, chunk_id: int | None = None) -> None:
        self.open_file, self.open_chunk = path, chunk_id
        if self.chunks_box is None:
            return
        data, err = await self.api_client.knowledge.chunks(path)
        self.chunks_box.clear()
        with self.chunks_box:
            if err or data is None:
                ui.label(err or "No chunks.").classes("text-xs text-rose-600")
                return
            render_chunks(data, chunk_id)

    # --- rendering ---------------------------------------------------------

    def _render_folders(self) -> None:
        if self.folder_select and self.status:
            options = folder_options(self.status.folder_infos)
            if options != self.folder_select.options:
                self.folder_select.set_options(options, value=self.folder)

    def _render_progress(self) -> None:
        state = self.status.ingestion if self.status else None
        self.progress_box.clear()
        if state is None:
            return
        with self.progress_box:
            if state.running:
                with ui.card().classes("w-full p-3 gap-1 shadow-xs border border-sky-200"):
                    total = max(state.total, 1)
                    ui.label(
                        f"Indexing knowledge/{state.folder} · {state.done} of {state.total} files"
                        + (" (rebuild)" if state.force else "")
                    ).classes("text-sm text-slate-700")
                    ui.linear_progress(value=state.done / total, show_value=False).props("rounded color=primary")
                    if state.current:
                        ui.label(state.current).classes("text-xs text-slate-500 truncate")
            elif state.finished_at:
                failed = bool(state.errors)
                with ui.row().classes(
                    "w-full items-center gap-2 no-wrap px-2 py-1 rounded-md "
                    + ("bg-rose-50 border border-rose-200" if failed else "bg-emerald-50 border border-emerald-200")
                ):
                    ui.icon("error" if failed else "check_circle",
                            color="negative" if failed else "positive").classes("text-base")
                    ui.label(f"Last run {ago(state.finished_at)}: {ingestion_summary(state)}").classes(
                        "text-xs text-slate-700 flex-1 truncate"
                    )
                    if failed:
                        with ui.button(icon="expand_more").props("flat round dense size=sm"):
                            with ui.menu().classes("max-w-[520px]"):
                                for error in state.errors[:30]:
                                    ui.label(error).classes("text-xs text-rose-700 px-3 py-1")

    def _render_files(self) -> None:
        if not self.status or not self.list_box or not self.summary_box:
            return
        movable = {f.path for f in self.status.files if f.status in MOVABLE}
        self.selected &= movable  # moved or deleted meanwhile
        self._render_summary()
        files = [f for f in self.status.files if not self.status_filter or f.status == self.status_filter]
        self.list_box.clear()
        with self.list_box:
            # Sources not loaded first: each waits for a file to upload
            if self.status_filter in (None, "not_loaded"):
                for waiting in self.status.placeholders:
                    placeholder_row(self.api_client, waiting, self.folder, self._after_placeholder)
            if not self.status.files and not self.status.placeholders:
                ui.label(
                    "No files here yet. Add documents (PDF, Word, PowerPoint, Excel, text, …) with the upload button, "
                    "or copy them into this folder and update the index (🔍)."
                ).classes("text-xs text-slate-500 p-2")
            for info in files:
                self._file_row(info)

    def _render_summary(self) -> None:
        """Counts and status filters; with files ticked, the move bar."""
        if not self.status or not self.summary_box:
            return
        counts = self.status.counts
        movable = [f for f in self.status.files if f.status in MOVABLE]
        self.summary_box.clear()
        with self.summary_box:
            ui.label(f"{plural(counts.files, 'file')} · {plural(counts.chunks, 'chunk')}").classes(
                "text-xs text-slate-600 mr-2"
            )
            waiting = len(self.status.placeholders)
            if waiting:
                active = self.status_filter == "not_loaded"
                ui.button(f"{waiting} not loaded", on_click=lambda: self._toggle_filter("not_loaded")).props(
                    "dense no-caps size=sm unelevated rounded color=orange-8" + ("" if active else " outline")
                ).tooltip("Sources a flow could not load: upload each one's file" if not active else "Show all files")
            for key, (label, color) in STATUS_STYLE.items():
                value = getattr(counts, key)
                if not value:
                    continue
                active = self.status_filter == key
                ui.button(f"{value} {label}", on_click=lambda k=key: self._toggle_filter(k)).props(
                    f"dense no-caps size=sm unelevated rounded color={color}"
                    + ("" if active else " outline")
                ).tooltip("Show only these files" if not active else "Show all files")
            if not movable:
                return
            ui.space()
            if self.selected:
                ui.label(f"{len(self.selected)} selected").classes("text-xs text-slate-700")
                chosen = [f for f in movable if f.path in self.selected]
                ui.button("Move…", icon="drive_file_move", on_click=lambda: move_dialog(
                    self.api_client, chosen, self.status.folders if self.status else [], self._after_move)).props(
                    "dense no-caps size=sm unelevated color=primary")
                ui.button("Clear", on_click=lambda: self._select(set())).props("flat dense no-caps size=sm")
            else:
                ui.button("Select all", icon="checklist", on_click=lambda: self._select(
                    {f.path for f in movable})).props("flat dense no-caps size=sm color=primary").tooltip(
                    "Tick files to move several at once")

    def _select(self, paths: set[str]) -> None:
        self.selected = set(paths)
        self._render_files()

    def _tick(self, path: str, on: bool) -> None:
        (self.selected.add if on else self.selected.discard)(path)
        self._render_summary()

    async def _after_move(self) -> None:
        self.selected.clear()
        await self.refresh(force=True)

    async def _after_placeholder(self, uploaded: bool) -> None:
        await self.refresh(force=True)
        if uploaded:
            await self.start_indexing(False)

    def _toggle_filter(self, key: str) -> None:
        self.status_filter = None if self.status_filter == key else key
        self._render_files()

    def _file_row(self, info: KnowledgeFileInfo) -> None:
        label, color = STATUS_STYLE[info.status]
        clickable = info.chunks > 0
        with ui.row().classes(
            "w-full items-center gap-2 no-wrap px-1 py-1.5 border-b border-slate-100 "
            + ("hover:bg-slate-50 cursor-pointer" if clickable else "")
        ) as row:
            if info.status in MOVABLE:
                ui.checkbox(value=info.path in self.selected,
                            on_change=lambda e, p=info.path: self._tick(p, e.value)).props("dense").on(
                    "click.stop", lambda: None).tooltip("Select to move several files at once")
            else:
                ui.element("div").classes("w-6 flex-none")  # keeps the badges in one column
            ui.badge(label, color=color).classes("w-24 flex-none justify-center")
            with ui.column().classes("gap-0 flex-1 min-w-0 overflow-hidden"):
                ui.label(short_path(info.path, self.folder)).classes("w-full text-sm text-slate-800 truncate")
                if info.source:
                    source_link(info.source)
                if info.error:
                    ui.label(info.error).classes("w-full text-xs text-rose-600 truncate").tooltip(info.error)
                elif info.status in STATUS_HELP:
                    ui.label(STATUS_HELP[info.status]).classes("w-full text-xs text-slate-500 truncate")
            ui.label(plural(info.chunks, "chunk") if info.chunks else "").classes(
                "text-xs text-slate-500 w-20 flex-none text-right whitespace-nowrap"
            )
            ui.label(size(info.size) if info.size else "").classes(
                "text-xs text-slate-500 w-16 flex-none text-right whitespace-nowrap"
            )
            ui.label(ago(info.indexed_at) if info.indexed_at else "").classes(
                "text-xs text-slate-500 w-20 flex-none text-right whitespace-nowrap"
            ).tooltip("indexed")
            if info.status not in ("missing", "outside"):
                ui.button(icon="drive_file_move").props("flat round dense size=sm color=grey-6").tooltip(
                    "Move to another folder (index entries and source URL go along)"
                ).on("click.stop", lambda i=info: move_dialog(
                    self.api_client, [i], self.status.folders if self.status else [], self._after_move))
            ui.button(icon="delete_outline").props("flat round dense size=sm color=grey-6").tooltip(
                "Delete the file and its index entries" if info.status != "missing"
                else "Remove from the index"
            ).on("click.stop", lambda i=info: self._delete_file_dialog(i))
        if clickable:
            row.on("click", lambda p=info.path: self.show_chunks(p))

    def _hit_card(self, position: int, hit: SearchHit) -> None:
        content = " ".join(hit.content.split())
        with ui.card().classes("w-full p-3 gap-1 shadow-xs cursor-pointer hover:bg-slate-50").on(
            "click", lambda h=hit: self.show_chunks(h.file_path, h.chunk_id)
        ):
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.badge(f"#{position}", color="primary").classes("flex-none")
                where = hit.file_path + (f" · {hit.header_path}" if hit.header_path else "")
                ui.label(where).classes("text-sm text-slate-800 truncate flex-1")
                if hit.chunk_index is not None:
                    ui.label(f"chunk {hit.chunk_index}").classes("text-xs text-slate-500 flex-none")
            if hit.source:
                source_link(hit.source)
            ui.label(score_line(hit)).classes("text-xs text-sky-700")
            ui.label(content[:SNIPPET] + ("…" if len(content) > SNIPPET else "")).classes(
                "text-xs text-slate-600"
            )



def source_link(url: str) -> None:
    """Where a file came from, opened in a new tab (not the row's or card's own click)."""
    ui.link(url, url, new_tab=True).classes("w-full text-xs text-sky-700 truncate block").tooltip(
        f"Taken from {url}").on("click.stop", lambda: None)


def render_chunks(data: FileChunks, selected: int | None) -> None:
    """A file's chunks as cards, the `selected` one marked and scrolled to."""
    sizes = [approx_tokens(c.content) for c in data.chunks]
    ui.label(data.path).classes("text-sm font-bold text-slate-800 break-all")
    if data.source:
        source_link(data.source)
    if not data.chunks:
        ui.label("Not in the index.").classes("text-xs text-slate-500")
        return
    ui.label(
        f"{plural(len(data.chunks), 'chunk')} · ≈ {round(sum(sizes) / len(sizes))} tokens on average, "
        f"{min(sizes)}–{max(sizes)}"
    ).classes("text-xs text-slate-500")
    target = None
    for chunk, tokens in zip(data.chunks, sizes):
        chosen = chunk.id == selected
        with ui.card().classes(
            "w-full p-2 gap-1 shadow-xs " + ("ring-2 ring-sky-400" if chosen else "")
        ) as card:
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.badge(str(chunk.chunk_index), color="primary" if chosen else "grey-6")
                ui.label(chunk.header_path or "(no heading)").classes("text-xs text-slate-600 truncate flex-1")
                ui.label(f"≈ {tokens} tokens · id {chunk.id}").classes("text-[11px] text-slate-400 flex-none")
            ui.label(chunk.content).classes("text-xs text-slate-800 whitespace-pre-wrap break-words")
        if chosen:
            target = card
    if target is not None:
        element_id = target.id
        ui.timer(0.3, lambda: ui.run_javascript(
            f"getHtmlElement({element_id})?.scrollIntoView({{behavior: 'smooth', block: 'center'}})"
        ), once=True)


async def render_source(container: ui.column, api_client: Any, path: str, chunk_id: int | None) -> None:
    """The inspector for a source chip in the chat: the file's chunks, the
    one the agent read marked."""
    container.clear()
    with container:
        with ui.row().classes(
            "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px] no-wrap"
        ):
            with ui.row().classes("items-center gap-2 min-w-0 no-wrap"):
                ui.label("SOURCE").classes("text-xs font-bold text-slate-400 tracking-wider")
                ui.label(f"knowledge/{path}").classes("text-[10px] font-mono text-slate-400 truncate")
            ui.button(icon="close", on_click=lambda: container.set_visibility(False)).props(
                "flat round dense color=grey-7").tooltip("Close panel")
        body = ui.column().classes("w-full flex-1 overflow-y-auto gap-2 items-stretch no-wrap")
    data, err = await api_client.knowledge.chunks(path)
    with body:
        if err or data is None:
            ui.label(err or "No chunks.").classes("text-xs text-rose-600")
            return
        render_chunks(data, chunk_id)
