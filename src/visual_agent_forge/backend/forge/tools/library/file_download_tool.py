"""
Visual Agent Forge - Web File Download Tool
===========================================
Downloads files from web URLs directly into the active session workbench directory
(workbench/<session_id>/) with file size enforcement and filename sanitization.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Reviewed & Refactored
AI Provenance:  AI-Assisted
"""

import re
import urllib.parse
from pathlib import Path
from typing import Annotated, Optional

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_FILE_SIZE_MB = 15


def _sanitize_filename(raw_filename: str) -> str:
    """Strips path components and illegal characters to prevent directory traversal attacks."""
    clean_name = Path(raw_filename).name
    clean_name = re.sub(r'[\\/*?:"<>|]', "_", clean_name)
    return clean_name or "downloaded_file.bin"


def _get_filename_from_response(response: httpx.Response, url: str) -> str:
    """Extracts the filename from Content-Disposition header or fallback URL/MIME parsing."""
    cd = response.headers.get("Content-Disposition")
    if cd:
        filenames = re.findall(
            r'filename\*?=["\']?(?:UTF-8\'\')?([^"\';]+)["\']?', cd, re.IGNORECASE
        )
        if filenames:
            return urllib.parse.unquote(filenames[0])

    parsed_url = urllib.parse.urlparse(url)
    url_filename = Path(parsed_url.path).name

    if url_filename and "." in url_filename:
        return urllib.parse.unquote(url_filename)

    content_type = response.headers.get("Content-Type", "").split(";")[0].strip()
    ext_map = {
        "text/csv": ".csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
        "application/vnd.ms-excel": ".xls",
        "application/pdf": ".pdf",
        "application/json": ".json",
        "text/plain": ".txt",
        "image/png": ".png",
        "image/jpeg": ".jpg",
    }
    ext = ext_map.get(content_type, ".bin")
    return f"downloaded_file{ext}"


@ollama_tool(
    name="download_file",
    description=(
        "Downloads a file (CSV, Excel, PDF, JSON, image, etc.) from a web URL and saves it "
        "directly into the current session workbench directory. Returns the local filename and path."
    ),
)
def download_file(
    _project: ProjectContext,
    _session_id: str,  # Injected framework parameter (Session ID)
    url: Annotated[
        str, Field(description="The direct HTTP/HTTPS URL of the file to download")
    ],
    filename: Annotated[
        Optional[str],
        Field(
            default=None,
            description=(
                "Optional custom filename to save as. If omitted, the filename is extracted "
                "automatically from HTTP headers or the URL."
            ),
        ),
    ] = None,
) -> str:
    """Downloads a file from a URL and stores it in workbench/<session_id>/."""
    try:
        # Isolated Session Workbench Path: workbench / <session_id> /
        session_workbench_dir = Path(_project.workbench_dir) / _session_id
        session_workbench_dir.mkdir(parents=True, exist_ok=True)

        with httpx.Client(
            timeout=30.0,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            follow_redirects=True,
        ) as client:
            with client.stream("GET", url) as response:
                response.raise_for_status()

                # Fast check via Content-Length header if available
                content_length = response.headers.get("Content-Length")
                if content_length:
                    size_mb = int(content_length) / (1024 * 1024)
                    if size_mb > MAX_FILE_SIZE_MB:
                        return (
                            f"Error: File size ({size_mb:.1f} MB) exceeds maximum allowed "
                            f"limit of {MAX_FILE_SIZE_MB} MB."
                        )

                # Determine and sanitize output filename
                raw_filename = filename or _get_filename_from_response(response, url)
                safe_filename = _sanitize_filename(raw_filename)
                file_path = session_workbench_dir / safe_filename

                downloaded_bytes = 0
                max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024

                # Stream chunks into session workbench
                with open(file_path, "wb") as f:
                    for chunk in response.iter_bytes(chunk_size=8192):
                        if chunk:
                            downloaded_bytes += len(chunk)
                            if downloaded_bytes > max_bytes:
                                f.close()
                                file_path.unlink(missing_ok=True)
                                return (
                                    "Error: Download aborted. File size exceeded maximum limit "
                                    f"of {MAX_FILE_SIZE_MB} MB."
                                )
                            f.write(chunk)

                size_kb = downloaded_bytes / 1024
                content_type = response.headers.get("Content-Type", "unknown")

                return (
                    f"Successfully downloaded file to session workbench!\n"
                    f"• Filename: {safe_filename}\n"
                    f"• Full Local Path: {file_path.as_posix()}\n"
                    f"• Size: {size_kb:.1f} KB\n"
                    f"• Content-Type: {content_type}\n\n"
                    f"You can reference '{safe_filename}' directly in subsequent tools."
                )

    except httpx.HTTPStatusError as e:
        return f"Error downloading file: HTTP {e.response.status_code} - {e.response.reason_phrase}"
    except httpx.HTTPError as e:
        return f"Error downloading file from '{url}': {e!s}"
    except Exception as e:
        return f"Error saving file: {e!s}"