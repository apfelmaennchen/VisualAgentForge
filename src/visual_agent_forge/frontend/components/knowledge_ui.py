"""
Visual Agent Forge - Knowledge view
===================================
The project's knowledge base (files in knowledge/, indexed for the agents'
knowledge_search tool):

- Files: every file of a folder with its index status, (re)indexing with
  progress; the chunks of a file open in the inspector column.
- Search: the same hybrid search the agents use, with the rank of both
  halves (meaning/vector and keywords/full text) per hit, to see why a
  chunk was found or not.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.dashboard import ago, plural, size
from visual_agent_forge.schemas.knowledge import (
    FileChunks,
    KnowledgeFileInfo,
    KnowledgeStatus,
    SearchHit,
)

STATUS_STYLE: dict[str, tuple[str, str]] = {
    # status: (label, badge color)
    "indexed": ("indexed", "positive"),
    "changed": ("changed", "warning"),
    "not_indexed": ("not indexed", "grey-6"),
    "failed": ("failed", "negative"),
    "unsupported": ("not supported", "grey-5"),
    "missing": ("file deleted", "grey-7"),
}
STATUS_HELP = {
    "changed": "The file changed after it was indexed; 'Update index' indexes it again.",
    "not_indexed": "Not in the index yet; 'Update index' adds it.",
    "unsupported": "Only .md, .txt, .pdf and .docx files are indexed.",
    "missing": "Still in the index, but the file is gone; 'Update index' removes it.",
}
LIMITS = {5: "5 hits", 10: "10 hits", 20: "20 hits"}
POLL_RUNNING = 1.0
POLL_IDLE = 10.0
SNIPPET = 320


def approx_tokens(text: str) -> int:
    # Rough rule for the embeddings tokenizer (about 4 characters per token)
    return max(1, round(len(text) / 4))


def folder_options(folders: list[str]) -> dict[str, str]:
    return {"": "knowledge/ (all)", **{f: f"{f}/" for f in folders}}


def short_path(path: str, folder: str) -> str:
    """The path below the selected folder."""
    prefix = f"{folder}/" if folder else ""
    return path[len(prefix):] if prefix and path.startswith(prefix) else path


def score_line(hit: SearchHit) -> str:
    parts = [f"score {hit.rrf_score:.4f}"]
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
                self.folder_select = ui.select(
                    folder_options([]), value=self.folder, label="Folder", on_change=self._on_folder
                ).props("dense options-dense outlined bg-white").classes("flex-1 min-w-[140px]")
                ui.button("Update index", icon="sync", on_click=lambda: self.start_indexing(False)).props(
                    "dense no-caps color=primary"
                ).tooltip("Index new and changed files of the folder, remove deleted ones")
                ui.button(icon="restart_alt", on_click=self._confirm_rebuild).props(
                    "flat round dense color=grey-7"
                ).tooltip("Rebuild: index every file of the folder again")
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
                            ui.button(icon="search", on_click=self.search).props("color=primary dense")
                        ui.label(
                            "The same hybrid search as the knowledge_search tool, in the selected folder: "
                            "'meaning' is the rank by embeddings, 'keywords' the full-text rank (BM25); "
                            "the score combines both."
                        ).classes("text-xs text-slate-500")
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
                self.folder = ""  # the folder was deleted meanwhile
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
        self.status = status
        self._render_folders()
        self._render_progress()
        self._render_files()

    async def _on_folder(self, e: Any) -> None:
        folder = e.value or ""
        if folder == self.folder:
            return
        self.folder = folder
        self.status_filter = None
        await self.refresh(force=True)

    def _on_mode(self, e: Any) -> None:
        self.mode = e.value or "files"
        self._apply_mode()

    def _apply_mode(self) -> None:
        if self.files_box and self.search_box:
            self.files_box.set_visibility(self.mode == "files")
            self.search_box.set_visibility(self.mode == "search")

    async def start_indexing(self, force: bool) -> None:
        state, err = await self.api_client.knowledge.index(self.folder, force=force)
        if err:
            ui.notify(err, color="warning")
            return
        self._was_running = True
        ui.notify(f"Indexing knowledge/{state.folder} …", color="info")
        await self.refresh(force=True)

    async def _confirm_rebuild(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[420px]"):
            ui.label(f"Rebuild knowledge/{self.folder}?").classes("text-sm font-bold")
            ui.label(
                "Every file of the folder is converted, chunked and embedded again, also the "
                "unchanged ones. Needed after changing the embeddings model or the chunk size; "
                "takes a while for many files."
            ).classes("text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Rebuild", icon="restart_alt", on_click=lambda: dialog.submit(True)).props(
                    "color=primary"
                )
        confirmed = await dialog
        dialog.delete()
        if confirmed:
            await self.start_indexing(True)

    async def search(self) -> None:
        query = (self.query_input.value or "").strip() if self.query_input else ""
        if not query:
            return
        hits, err = await self.api_client.knowledge.search(
            query, sub_path=self.folder or None, limit=int(self.limit_select.value or 5)
        )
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
            self._render_chunks(data, chunk_id)

    # --- rendering ---------------------------------------------------------

    def _render_folders(self) -> None:
        if self.folder_select and self.status:
            options = folder_options(self.status.folders)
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
        counts = self.status.counts
        self.summary_box.clear()
        with self.summary_box:
            ui.label(f"{plural(counts.files, 'file')} · {plural(counts.chunks, 'chunk')}").classes(
                "text-xs text-slate-600 mr-2"
            )
            for key, (label, color) in STATUS_STYLE.items():
                value = getattr(counts, key)
                if not value:
                    continue
                active = self.status_filter == key
                ui.button(f"{value} {label}", on_click=lambda k=key: self._toggle_filter(k)).props(
                    f"dense no-caps size=sm unelevated rounded color={color}"
                    + ("" if active else " outline")
                ).tooltip("Show only these files" if not active else "Show all files")

        files = [f for f in self.status.files if not self.status_filter or f.status == self.status_filter]
        self.list_box.clear()
        with self.list_box:
            if not self.status.files:
                ui.label(
                    "No files here yet. Put documents into the project's knowledge/ folder "
                    "(.md, .txt, .pdf, .docx) and press 'Update index'."
                ).classes("text-xs text-slate-500 p-2")
            for info in files:
                self._file_row(info)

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
            ui.badge(label, color=color).classes("w-24 flex-none justify-center")
            with ui.column().classes("gap-0 flex-1 min-w-0 overflow-hidden"):
                ui.label(short_path(info.path, self.folder)).classes("w-full text-sm text-slate-800 truncate")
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
            ui.label(score_line(hit)).classes("text-xs text-sky-700")
            ui.label(content[:SNIPPET] + ("…" if len(content) > SNIPPET else "")).classes(
                "text-xs text-slate-600"
            )

    def _render_chunks(self, data: FileChunks, selected: int | None) -> None:
        sizes = [approx_tokens(c.content) for c in data.chunks]
        ui.label(data.path).classes("text-sm font-bold text-slate-800 break-all")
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
