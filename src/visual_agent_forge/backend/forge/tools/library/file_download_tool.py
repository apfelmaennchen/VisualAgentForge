import re
import urllib.parse
from pathlib import Path
from typing import Annotated

import httpx
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

MAX_FILE_SIZE_MB = 10


def _get_filename_from_response(response: httpx.Response, url: str) -> str:
    """Extracts the filename from Content-Disposition header or fallback URL parsing."""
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
    }
    ext = ext_map.get(content_type, ".bin")
    return f"downloaded_file{ext}"


@ollama_tool(
    name="download_file",
    description=(
        "Downloads a file (CSV, Excel, PDF, JSON, etc.) from a web URL and saves it locally. "
        "Returns the local file path and metadata so other tools can process it."
    ),
)
def download_file(
    url: Annotated[
        str, Field(description="The direct HTTP/HTTPS URL of the file to download")
    ],
    filename: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "Optional custom filename to save as. If omitted, the name is extracted"
                " automatically."
            ),
        ),
    ] = None,
    _work_dir: Annotated[
        Path | None,
        Field(default=None, description="Internal context for working directory"),
    ] = None,
) -> str:
    """Downloads a file from a URL and stores it in the local working directory."""
    try:
        client = httpx.Client(
            timeout=30.0,
            headers={"User-Agent": "Mozilla/5.0"},
            follow_redirects=True,
        )
        with client.stream("GET", url) as response:
            response.raise_for_status()

            content_length = response.headers.get("Content-Length")
            if content_length:
                size_mb = int(content_length) / (1024 * 1024)
                if size_mb > MAX_FILE_SIZE_MB:
                    return (
                        f"Error: File size ({size_mb:.1f} MB) exceeds maximum allowed"
                        f" limit of {MAX_FILE_SIZE_MB} MB."
                    )

            target_filename = filename or _get_filename_from_response(response, url)
            target_filename = re.sub(r'[\\/*?:"<>|]', "_", target_filename)

            target_dir = _work_dir if _work_dir else Path.cwd()
            file_path = (target_dir / target_filename).resolve()

            downloaded_bytes = 0
            max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024

            with open(file_path, "wb") as f:
                for chunk in response.iter_bytes(chunk_size=8192):
                    if chunk:
                        downloaded_bytes += len(chunk)
                        if downloaded_bytes > max_bytes:
                            f.close()
                            file_path.unlink(missing_ok=True)
                            return (
                                "Error: Download aborted. File exceeded maximum limit"
                                f" of {MAX_FILE_SIZE_MB} MB."
                            )
                        f.write(chunk)

            size_kb = downloaded_bytes / 1024
            content_type = response.headers.get("Content-Type", "unknown")

            return (
                f"Successfully downloaded file!\n"
                f"• Local Path: {file_path.as_posix()}\n"
                f"• Size: {size_kb:.1f} KB\n"
                f"• Content-Type: {content_type}\n\n"
                "You can now use this local path with other analysis tools"
                " (e.g., analyze_tabular_file)."
            )

    except httpx.HTTPError as e:
        return f"Error downloading file from '{url}': {e!s}"
    except Exception as e:
        return f"Error saving file: {e!s}"