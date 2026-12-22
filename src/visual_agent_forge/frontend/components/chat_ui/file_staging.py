"""
Visual Agent Forge - Chat File Staging
======================================
Files attached in the chat: uploaded to the session's work folder at once,
shown as chips, and named in the message that is sent, so the agent knows
they are there. Tools find them by file name in the session's folder.

A chip's book icon also puts the file into the knowledge base (indexed in
the background): this chat reads the attached file directly, later chats
and flows find it by search. A file the inspector can show (PDF, image,
Markdown, text) is shown there when it is attached, and again on a click
on its chip.
"""

from typing import Any

import httpx
from nicegui import ui, events

from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient
from visual_agent_forge.frontend.components.file_preview import PREVIEW_SUFFIXES, open_preview
from visual_agent_forge.schemas.knowledge import SUPPORTED_SUFFIXES


class FileStaging:
    """Handles staging, rendering, and payload building for file uploads."""

    def __init__(self, api_client: BackendApiClient):
        self.api_client = api_client
        self.staged_files: list[dict[str, Any]] = []
        self.file_list_container: ui.row | None = None

    def set_container(self, container: ui.row) -> None:
        self.file_list_container = container

    def clear(self) -> None:
        self.staged_files.clear()
        self.refresh_chips()

    def remove_file(self, file_info: dict[str, Any]) -> None:
        if file_info in self.staged_files:
            self.staged_files.remove(file_info)
            self.refresh_chips()

    def refresh_chips(self) -> None:
        if not self.file_list_container:
            return

        with self.file_list_container:
            self.file_list_container.clear()
            for file_info in self.staged_files:
                chip = ui.chip(file_info["name"], icon="attach_file").classes("bg-slate-200 text-slate-700")
                if self._previewable(file_info):
                    chip.classes("cursor-pointer").tooltip("Show in the inspector").on(
                        "click", lambda f=file_info: self._preview(f))
                with chip:
                    if file_info["name"].lower().endswith(SUPPORTED_SUFFIXES):
                        added = file_info.get("knowledge")
                        ui.icon("menu_book" if added else "library_add").classes(
                            ("text-teal-700" if added else "cursor-pointer text-slate-500 hover:text-slate-800") + " ml-1"
                        ).tooltip(
                            "In the knowledge base (indexed in the background)" if added else
                            "Also add to the knowledge base: this chat reads the file directly, "
                            "later chats and flows find it by search once it is indexed"
                        ).on("click.stop", lambda f=file_info: self.add_to_knowledge(f))
                    ui.icon("cancel").classes(
                        "cursor-pointer text-slate-500 hover:text-slate-800 ml-1"
                    ).on("click.stop", lambda f=file_info: self.remove_file(f))

    @staticmethod
    def _previewable(file_info: dict[str, Any]) -> bool:
        return file_info["name"].lower().endswith(PREVIEW_SUFFIXES)

    @staticmethod
    def _preview(file_info: dict[str, Any], auto: bool = False) -> None:
        open_preview("workbench", f"{file_info['session']}/{file_info['name']}", auto=auto)

    async def handle_upload(
        self, e: events.UploadEventArguments, session_id: str
    ) -> None:
        try:
            file_bytes = await e.file.read()
            filename = e.file.name
            # Fallback for missing browser mime-type
            mime_type = e.file.content_type or "application/octet-stream"

            result, err = await self.api_client.files.upload_file(
                filename=filename,
                file_bytes=file_bytes,
                mime_type=mime_type,
                file_type="workbench",
                session_id=session_id,
            )

            if err:
                ui.notify(f"⚠️ Upload error: {err}", color="negative")
                return

            # The name the server stored the file under (it keeps the base name only)
            stored = (result or {}).get("filename") or filename
            self.staged_files = [f for f in self.staged_files if f["name"] != stored]  # uploaded again: replaced
            file_info = {"name": stored, "session": session_id}
            self.staged_files.append(file_info)
            self.refresh_chips()
            if self._previewable(file_info):
                self._preview(file_info, auto=True)
            ui.notify(f"File uploaded: {filename}", color="positive")

        except httpx.HTTPError as err:
            ui.notify(f"⚠️ Network error during upload: {err}", color="negative")
        except Exception as err:
            ui.notify(f"⚠️ Unexpected upload error: {err}", color="negative")

    async def add_to_knowledge(self, file_info: dict[str, Any]) -> None:
        if file_info.get("knowledge"):
            return
        result, err = await self.api_client.knowledge.add_work_file(f"{file_info['session']}/{file_info['name']}")
        if err or result is None:
            ui.notify(f"⚠️ {err}", color="negative")
            return
        file_info["knowledge"] = True
        later = "indexed in the background" if result.indexing else "indexed right after the running index update"
        # Before the chips are redrawn: the icon clicked is the notice's context
        ui.notify(f"Added to knowledge/{result.path}, {later}. This chat reads the attached file directly.",
                  color="positive")
        self.refresh_chips()

    def prepare_user_payload(self, prompt_text: str, session_id: str) -> str:
        full_content = prompt_text.strip() if prompt_text else ""

        if self.staged_files:
            file_msg = "Files uploaded to your work folder:\n" + "\n".join(
                f["name"] for f in self.staged_files
            )
            full_content = (
                f"{full_content}\n\n[{file_msg}]"
                if full_content
                else f"[{file_msg}]"
            )

            self.clear()

        return full_content
