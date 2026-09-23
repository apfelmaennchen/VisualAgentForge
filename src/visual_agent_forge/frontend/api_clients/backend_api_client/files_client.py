import json
from typing import Any, Dict, List, Optional, Tuple, Union
import httpx


class FilesClient:
    """Sub-client for managing file operations via the /api/v1/files endpoints."""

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

    async def upload_file(
        self,
        file_type: str,
        filename: str,
        file_bytes: bytes,
        mime_type: str = "application/octet-stream",
        session_id: Optional[str] = None,
        sub_path: Optional[str] = None,
        timeout: float = 30.0,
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
        url = f"{self._base_url}/api/v1/files/{file_type}/{filename.lstrip('/')}"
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
        url = f"{self._base_url}/api/v1/files/{file_type}/{filename.lstrip('/')}"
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
        url = f"{self._base_url}/api/v1/files/{file_type}/{filename.lstrip('/')}"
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

    @staticmethod
    def _parse_error_response(res: httpx.Response) -> str:
        """Utility method to parse FastAPI error details."""
        err_detail = res.text
        try:
            err_json = res.json()
            if "detail" in err_json:
                err_detail = (
                    json.dumps(err_json["detail"])
                    if isinstance(err_json["detail"], (dict, list))
                    else str(err_json["detail"])
                )
        except Exception:
            pass
        return f"HTTP {res.status_code}: {err_detail}"