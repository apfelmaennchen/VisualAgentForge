"""
Visual Agent Forge - Chat File Staging
======================================
Files attached in the chat: uploaded to the session's work folder at once,
shown as chips, and named in the message that is sent, so the agent knows
they are there. Tools find them by file name in the session's folder.
"""

from typing import Any

import httpx
from nicegui import ui, events

from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient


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
                with ui.chip(file_info["name"], icon="attach_file").classes(
                    "bg-slate-200 text-slate-700"
                ):
                    ui.icon("cancel").classes(
                        "cursor-pointer text-slate-500 hover:text-slate-800 ml-1"
                    ).on("click", lambda f=file_info: self.remove_file(f))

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
            self.staged_files.append({"name": stored})
            self.refresh_chips()
            ui.notify(f"File uploaded: {filename}", color="positive")

        except httpx.HTTPError as err:
            ui.notify(f"⚠️ Network error during upload: {err}", color="negative")
        except Exception as err:
            ui.notify(f"⚠️ Unexpected upload error: {err}", color="negative")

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
