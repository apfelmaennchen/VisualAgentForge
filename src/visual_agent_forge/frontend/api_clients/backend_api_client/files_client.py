from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_text
from visual_agent_forge.schemas.files import FolderDeleteResponse, FolderListing, FolderRequest, FolderResponse


def _quoted(filename: str) -> str:
    """A path for the URL: '#', '?' or '%' in a file name ('Offer #3.pdf')
    would otherwise cut it short."""
    return quote(filename.lstrip("/"), safe="/")


class FilesClient:
    """Sub-client for /api/v1/files, the project's file system: definition
    files, knowledge files and folders (the index follows), work files."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url.rstrip("/")

    async def list_files(self, file_type: str) -> Tuple[Optional[List[str]], Optional[str]]:
        """Lists the .md files of a definition folder (agents, tasks, flows, skills)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/files/{file_type}", timeout=10.0)
            if res.status_code == 200:
                return res.json(), None
            return None, self._parse_error_response(res)
        except httpx.HTTPError as e:
            return None, f"Error listing files: {e}"

    async def definition_paths(self, file_type: str) -> Tuple[Optional[dict], Optional[str]]:
        """Agents, tasks or flows: id → path below the folder (files may sit
        in sub-folders, the id is the file name)."""
        try:
            res = await self._client.get(f"{self._base_url}/api/v1/files/ids/{file_type}", timeout=10.0)
            if res.status_code == 200:
                return res.json(), None
            return None, self._parse_error_response(res)
        except httpx.HTTPError as e:
            return None, f"Error listing files: {e}"

    async def list_folder(self, area: str, path: str = "") -> Tuple[Optional[FolderListing], Optional[str]]:
        """One folder of the work folder or of knowledge/ (the file browser)."""
        try:
            res = await self._client.get(
                f"{self._base_url}/api/v1/files/list/{area}", params={"path": path}, timeout=15.0
            )
            if res.status_code == 200:
                return FolderListing.model_validate(res.json()), None
            return None, error_text(res)
        except httpx.HTTPError as e:
            return None, f"Error listing the folder: {e}"

    async def upload_file(
        self,
        file_type: str,
        filename: str,
        file_bytes: bytes,
        mime_type: str = "application/octet-stream",
        session_id: Optional[str] = None,
        sub_path: Optional[str] = None,
        timeout: float = 30.0,
        source_url: Optional[str] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Uploads a file via multipart/form-data to /api/v1/files/{file_type}.
        """
        url = f"{self._base_url}/api/v1/files/{file_type}"

        data = {}
        if session_id:
            data["session_id"] = session_id
        if sub_path:
            data["sub_path"] = sub_path
        if source_url:
            data["source_url"] = source_url

        files = {"file": (filename, file_bytes, mime_type)}

        try:
            res = await self._client.post(
                url,
                data=data if data else None,
                files=files,
                timeout=timeout,
            )

            if res.status_code in (200, 201):
                return res.json(), None

            return None, self._parse_error_response(res)

        except httpx.HTTPError as e:
            return None, f"Error uploading file: {e}"

    async def download_file(
        self,
        file_type: str,
        filename: str,
        session_id: Optional[str] = None,
        timeout: float = 30.0,
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Downloads a file as raw bytes from /api/v1/files/{file_type}/{filename}.
        `filename` can include sub-paths (e.g., 'web_search/scrape.md').
        """
        url = f"{self._base_url}/api/v1/files/{file_type}/{_quoted(filename)}"
        params = {}
        if session_id:
            params["session_id"] = session_id

        try:
            res = await self._client.get(
                url,
                params=params if params else None,
                timeout=timeout,
            )

            if res.status_code == 200:
                return res.content, None

            return None, self._parse_error_response(res)

        except httpx.HTTPError as e:
            return None, f"Error downloading file: {e}"

    async def preview(
        self, file_type: str, path: str, page: int = 1, timeout: float = 30.0,
    ) -> Tuple[Optional[bytes], str, int, Optional[str]]:
        """(image bytes, media type, page count, error): a PDF page as PNG or an
        image, from /api/v1/files/preview/{file_type}/{path}; `path` is relative
        to the work or knowledge folder (e.g. 'flow-x-1/rechnung.pdf')."""
        url = f"{self._base_url}/api/v1/files/preview/{file_type}/{_quoted(path)}"
        try:
            res = await self._client.get(url, params={"page": page}, timeout=timeout)
            if res.status_code == 200:
                pages = int(res.headers.get("X-Page-Count") or 1)
                return res.content, res.headers.get("content-type", "image/png"), pages, None
            return None, "", 0, self._parse_error_response(res)
        except httpx.HTTPError as e:
            return None, "", 0, f"Error loading the preview: {e}"

    async def download_as_text(
        self,
        file_type: str,
        filename: str,
        session_id: Optional[str] = None,
        encoding: str = "utf-8",
        timeout: float = 30.0,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Downloads a text/markdown file as a string for use in GUI editors.
        """
        file_bytes, err = await self.download_file(
            file_type=file_type,
            filename=filename,
            session_id=session_id,
            timeout=timeout,
        )

        if err:
            return None, err

        if file_bytes is None:
            return None, "Received empty file content."

        try:
            return file_bytes.decode(encoding), None
        except UnicodeDecodeError as e:
            return None, f"Failed to decode file content with encoding '{encoding}': {e}"

    async def save_file_content(
        self,
        file_type: str,
        filename: str,
        content: str,
        session_id: Optional[str] = None,
        timeout: float = 30.0,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Updates or creates a text file using PUT with plain text content.
        Ideal for saving modifications directly from GUI editors.
        """
        url = f"{self._base_url}/api/v1/files/{file_type}/{_quoted(filename)}"
        params = {}
        if session_id:
            params["session_id"] = session_id

        try:
            res = await self._client.put(
                url,
                content=content,
                headers={"Content-Type": "text/plain"},
                params=params if params else None,
                timeout=timeout,
            )

            if res.status_code in (200, 201):
                return res.json(), None

            return None, self._parse_error_response(res)

        except httpx.HTTPError as e:
            return None, f"Error saving file content: {e}"

    async def delete_file(
        self,
        file_type: str,
        filename: str,
        session_id: Optional[str] = None,
        timeout: float = 30.0,
    ) -> Tuple[bool, Optional[str]]:
        """
        Deletes a file from /api/v1/files/{file_type}/{filename}.
        """
        url = f"{self._base_url}/api/v1/files/{file_type}/{_quoted(filename)}"
        params = {}
        if session_id:
            params["session_id"] = session_id

        try:
            res = await self._client.delete(
                url,
                params=params if params else None,
                timeout=timeout,
            )

            if res.status_code == 204:
                return True, None

            return False, self._parse_error_response(res)

        except httpx.HTTPError as e:
            return False, f"Error deleting file: {e}"

    async def create_folder(
        self, file_type: str, path: str, session_id: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """Creates a folder (knowledge/ or a session's work folder); returns its path."""
        try:
            res = await self._client.post(
                f"{self._base_url}/api/v1/files/folders/{file_type}",
                json=FolderRequest(path=path).model_dump(),
                params={"session_id": session_id} if session_id else None, timeout=10.0,
            )
            if res.status_code in (200, 201):
                return FolderResponse.model_validate(res.json()).path, None
            return None, error_text(res)
        except httpx.HTTPError as e:
            return None, f"Error creating the folder: {e}"

    async def delete_folder(
        self, file_type: str, path: str, session_id: Optional[str] = None
    ) -> Tuple[Optional[int], Optional[str]]:
        """Deletes a folder with its files; returns how many left the knowledge index."""
        params = {"path": path, **({"session_id": session_id} if session_id else {})}
        try:
            res = await self._client.delete(
                f"{self._base_url}/api/v1/files/folders/{file_type}", params=params, timeout=60.0,
            )
            if res.status_code == 200:
                return FolderDeleteResponse.model_validate(res.json()).removed_from_index, None
            return None, error_text(res)
        except httpx.HTTPError as e:
            return None, f"Error deleting the folder: {e}"

    @staticmethod
    def _parse_error_response(res: httpx.Response) -> str:
        return f"HTTP {res.status_code}: {error_text(res)}"
