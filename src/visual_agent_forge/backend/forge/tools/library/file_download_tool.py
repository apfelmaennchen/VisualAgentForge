"""
Visual Agent Forge - File Download Tool
=======================================
Downloads a file from an http(s) URL into the session folder
(workbench/<session_id>/), with size and time limits. Existing files are
never overwritten; a numbered name is used instead.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
import time
import urllib.parse
from pathlib import Path
from typing import Annotated, Any

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.http_utils import (
    content_length,
    format_size,
    public_request_hooks,
    validate_public_url,
)
from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    safe_filename,
    session_dir,
    unique_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_FILE_SIZE_MB = 15
TIMEOUT_SECONDS = 30.0  # per network operation (connect, each read)
MAX_TOTAL_SECONDS = 120.0  # whole transfer
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VisualAgentForge"

EXTENSIONS_BY_TYPE = {
    "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel": ".xls",
    "application/pdf": ".pdf",
    "application/json": ".json",
    "text/plain": ".txt",
    "text/html": ".html",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


def filename_from_response(headers: httpx.Headers, url: str) -> str:
    """File name from Content-Disposition, else from the URL path, else
    "download" plus an extension for the content type."""
    disposition = headers.get("Content-Disposition") or ""
    # filename*=UTF-8''name.pdf wins over filename="name.pdf" (RFC 6266)
    encoded = re.search(r"filename\*\s*=\s*[^']*'[^']*'([^;]+)", disposition, re.IGNORECASE)
    plain = re.search(r'filename\s*=\s*"?([^";]+)"?', disposition, re.IGNORECASE)
    for match in (encoded, plain):
        if match:
            name = urllib.parse.unquote(match.group(1).strip())
            if name:
                return name

    url_name = urllib.parse.unquote(Path(urllib.parse.urlsplit(url).path).name)
    if "." in url_name:
        return url_name

    content_type = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
    return f"download{EXTENSIONS_BY_TYPE.get(content_type, '.bin')}"


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="download_file",
    description=(
        "Downloads a file (CSV, Excel, PDF, JSON, image, ...) from an http(s) URL into "
        "the session's work folder and returns the local file name for other tools. "
        f"Maximum size {MAX_FILE_SIZE_MB} MB; existing files are not overwritten."
    ),
    data_note='{files: [file name], paths: [workbench/... path], size (bytes), content_type}',
)
def download_file(
    _project: ProjectContext,
    _session_id: str,
    url: Annotated[str, Field(description="Direct http(s) URL of the file")],
    filename: Annotated[
        str | None,
        Field(
            default=None,
            description="Optional file name to save as; by default taken from the server or the URL.",
        ),
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    validate_public_url(url, _project)
    target_dir = session_dir(_project, _session_id, create=True)
    max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024

    with httpx.Client(
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        event_hooks=public_request_hooks(_project),  # redirects stay public too
    ) as client, client.stream("GET", url) as response:
        if response.status_code >= 400:
            raise ValueError(f"HTTP {response.status_code} {response.reason_phrase} for '{url}'.")

        announced = content_length(response.headers)
        if announced is not None and announced > max_bytes:
            raise ValueError(
                f"File exceeds the limit of {MAX_FILE_SIZE_MB} MB (size: {format_size(announced)})."
            )

        name = safe_filename(filename or filename_from_response(response.headers, str(response.url)), "download.bin")
        target = unique_path(target_dir, name)
        partial = target.with_name(target.name + ".part")

        started = time.monotonic()
        received = 0
        try:
            with open(partial, "wb") as file:
                for chunk in response.iter_bytes(chunk_size=64 * 1024):
                    received += len(chunk)
                    if received > max_bytes:
                        raise ValueError(f"Download aborted: file exceeds {MAX_FILE_SIZE_MB} MB.")
                    if time.monotonic() - started > MAX_TOTAL_SECONDS:
                        raise TimeoutError(f"Download aborted after {MAX_TOTAL_SECONDS:g} s.")
                    file.write(chunk)
            # Only complete downloads get the real name
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)

        content_type = response.headers.get("Content-Type", "unknown")

    if _json_output:
        return {"files": [target.name], "paths": [display_path(_project, target)],
                "size": received, "content_type": content_type}
    renamed = f" (a file named '{name}' already existed)" if target.name != name else ""
    return (
        f"Downloaded '{target.name}'{renamed}\n"
        f"• Location: {display_path(_project, target)}\n"
        f"• Size: {format_size(received)}\n"
        f"• Content-Type: {content_type}\n\n"
        f"Use '{target.name}' as file name in other tools."
    )
