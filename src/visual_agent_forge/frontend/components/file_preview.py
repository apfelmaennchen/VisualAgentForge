"""
Visual Agent Forge - Document preview
=====================================
Documents an agent or a flow created (a PDF from render_typst, a chart as
PNG or SVG, a Markdown draft from write_text_file) shown in the inspector: page by page, with download. Chat
answers name them as chips that open the preview; a flow's result, which
is in the inspector already, shows them as thumbnails.

Files are found in the texts the tools return ("Rendered
workbench/<session>/invoice.pdf."), the way display_path writes them. The
frontend server fetches the images with the project's key; the browser
gets them as data URLs, never the key.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.event_bus import bus

# Steps that name files without having made or read them: a skill's
# instructions (run_flows shows an example path) and the model's thinking
INSTRUCTION_TOOLS = frozenset({"load_skill_profile", "load_skill_resource"})
NOT_DOCUMENTS = frozenset({"thinking", "thinking_live"})
DOCUMENT = re.compile(r"\b(workbench|knowledge)/([^\s'\"`<>()\[\]|]+?\.(?:pdf|png|jpe?g|svg))\b", re.IGNORECASE)
# A text file counts only where a tool wrote it: a draft Trico keeps. A
# Markdown file merely read (a note, a page of the knowledge base) is not
# a document the turn made
TEXT_DOCUMENT = re.compile(r"\b(workbench)/([^\s'\"`<>()\[\]|]+?\.(?:md|txt))\b", re.IGNORECASE)
WRITING_TOOLS = frozenset({"write_text_file", "edit_text_file"})
TEXT_SUFFIXES = (".md", ".txt")
# What the inspector shows (the documents above and the text files)
PREVIEW_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".svg", *TEXT_SUFFIXES)
MAX_TEXT_BYTES = 400_000
MAX_DOCUMENTS = 8


def _wrote(step: dict[str, Any]) -> bool:
    """A tool step that wrote a text file: the writing tools, and
    get_flow_run saving a run's result (save_as)."""
    if step.get("is_error"):
        return False
    return step.get("name") in WRITING_TOOLS or (
        step.get("name") == "get_flow_run" and str(step.get("result") or "").startswith("Saved "))


def find_documents(values: Iterable[Any]) -> list[tuple[str, str]]:
    """(folder, path) of the documents named in these values (texts, or
    dicts and lists holding texts), in order, each once."""
    found: list[tuple[str, str]] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            for folder, path in DOCUMENT.findall(value):
                item = (folder.lower(), path)
                if item not in found:
                    found.append(item)
        elif isinstance(value, dict):
            if value.get("type") in NOT_DOCUMENTS or (
                    value.get("type") == "tool" and value.get("name") in INSTRUCTION_TOOLS):
                return
            if value.get("type") == "tool" and _wrote(value):
                for folder, path in TEXT_DOCUMENT.findall(str(value.get("result") or "")):
                    if (folder.lower(), path) not in found:
                        found.append((folder.lower(), path))
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    for value in values:
        walk(value)
    return found[:MAX_DOCUMENTS]


def data_url(content: bytes, media_type: str) -> str:
    return f"data:{media_type};base64,{base64.b64encode(content).decode('ascii')}"


def open_preview(folder: str, path: str, auto: bool = False) -> None:
    """auto: as for a document an agent made, never over a file the user
    opened in the inspector."""
    bus.emit("open_inspector", {"mode": "file_preview", "folder": folder, "path": path, "auto": auto})


def render_document_chips(documents: list[tuple[str, str]]) -> None:
    """Under a chat answer: one chip per document; a click shows it in the inspector."""
    if not documents:
        return
    with ui.row().classes("w-full items-center gap-1"):
        for folder, path in documents:
            icon = ("picture_as_pdf" if path.lower().endswith(".pdf")
                    else "article" if path.lower().endswith(TEXT_SUFFIXES) else "image")
            ui.chip(path.rsplit("/", 1)[-1], icon=icon, on_click=lambda _, f=folder, p=path: open_preview(f, p)).props(
                "dense clickable outline color=primary"
            ).classes("text-xs").tooltip("Show in the inspector")


async def render_thumbnails(api_client: Any, documents: list[tuple[str, str]]) -> None:
    """In a flow's result: the first page of each document, a click opens it."""
    if not documents:
        return
    ui.label("Documents").classes("text-xs font-bold text-slate-500")
    with ui.row().classes("w-full gap-3"):
        for folder, path in documents:
            content, media, _, err = await api_client.files.preview(folder, path)
            with ui.column().classes("items-center gap-1 w-[140px] cursor-pointer").on(
                "click", lambda _, f=folder, p=path: open_preview(f, p)
            ).tooltip("Open in the preview"):
                if content:
                    ui.image(data_url(content, media)).classes("w-[140px] border border-slate-200 shadow-sm bg-white")
                else:
                    ui.icon("broken_image", color="grey-5").classes("text-4xl").tooltip(err or "")
                ui.label(path.rsplit("/", 1)[-1]).classes("text-[11px] text-slate-600 break-all text-center")


class FilePreview:
    """The inspector's preview of one document: page navigation, download.
    The page shown is its state."""

    def __init__(
        self, container: ui.column, api_client: Any, folder: str, path: str,
        on_back: Callable[[], Awaitable[None]] | None = None, back_label: str = "Back to the result",
    ) -> None:
        """`on_back`: where the close button leads (e.g. the flow result or
        the file browser the document was opened from); without it, it
        closes the panel."""
        self.container = container
        self.on_back = on_back
        self.back_label = back_label
        self.api_client = api_client
        self.folder = folder
        self.path = path
        self.page = 1
        self.pages = 1
        self.body: ui.column | None = None

    async def render(self) -> None:
        self.container.clear()
        with self.container:
            with ui.row().classes(
                "w-full items-center justify-between pb-2 border-b border-slate-200 flex-none h-[42px] no-wrap"
            ):
                with ui.row().classes("items-center gap-2 min-w-0 no-wrap"):
                    ui.label("PREVIEW").classes("text-xs font-bold text-slate-400 tracking-wider")
                    ui.label(f"{self.folder}/{self.path}").classes("text-[10px] font-mono text-slate-400 truncate")
                with ui.row().classes("items-center gap-0 no-wrap"):
                    ui.button(icon="download", on_click=self._download).props(
                        "flat round dense color=primary").tooltip("Download")
                    if self.on_back:
                        ui.button(icon="close", on_click=self.on_back).props(
                            "flat round dense color=grey-7").tooltip(self.back_label)
                    else:
                        ui.button(icon="close", on_click=lambda: self.container.set_visibility(False)).props(
                            "flat round dense color=grey-7").tooltip("Close panel")
            self.body = ui.column().classes("w-full flex-1 overflow-y-auto items-center gap-2 no-wrap")
        await self._show()

    async def _show(self) -> None:
        if self.path.lower().endswith(TEXT_SUFFIXES):
            await self._show_text()
            return
        content, media, pages, err = await self.api_client.files.preview(self.folder, self.path, page=self.page)
        if self.body is None:
            return
        self.body.clear()
        with self.body:
            if err or not content:
                ui.label(err or "No preview.").classes("text-xs text-rose-700")
                return
            self.pages = pages
            if pages > 1:
                with ui.row().classes("items-center gap-2"):
                    ui.button(icon="chevron_left", on_click=lambda: self._turn(-1)).props(
                        f"flat round dense {'disable' if self.page <= 1 else ''}")
                    ui.label(f"Page {self.page} of {pages}").classes("text-xs text-slate-600")
                    ui.button(icon="chevron_right", on_click=lambda: self._turn(1)).props(
                        f"flat round dense {'disable' if self.page >= pages else ''}")
            # The whole page, scrolled when taller than the panel: shrunk in the
            # column and filled ('cover'), it lost its top and bottom lines
            ui.image(data_url(content, media)).props("fit=contain").classes(
                "w-full flex-none border border-slate-200 shadow-sm bg-white")

    async def _show_text(self) -> None:
        """A text file as it is now (a draft is changed over time): Markdown
        rendered, text as it is."""
        content, err = await self.api_client.files.download_file(self.folder, self.path)
        if self.body is None:
            return
        self.body.clear()
        with self.body:
            if err or content is None:
                ui.label(err or "Could not load the file.").classes("text-xs text-rose-700")
                return
            if len(content) > MAX_TEXT_BYTES:
                ui.label(f"Too large to show here ({len(content) // 1024} KB); download it.").classes(
                    "text-xs text-slate-500")
                return
            text = content.decode("utf-8", errors="replace")
            if self.path.lower().endswith(".md"):
                ui.markdown(text).classes("w-full text-sm break-words self-start")
            else:
                ui.label(text).classes("w-full whitespace-pre-wrap break-words font-mono text-xs self-start")

    async def _turn(self, step: int) -> None:
        self.page = min(max(1, self.page + step), self.pages)
        await self._show()

    async def _download(self) -> None:
        content, err = await self.api_client.files.download_file(self.folder, self.path)
        if err or content is None:
            ui.notify(f"⚠️ {err}", color="negative")
            return
        ui.download.content(content, self.path.rsplit("/", 1)[-1])
