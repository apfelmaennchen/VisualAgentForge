"""Sub-client for /api/v1/knowledge: index status, indexing, chunks and search."""

from __future__ import annotations

from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from visual_agent_forge.schemas.knowledge import (
    FileChunks,
    IndexRequest,
    IngestionState,
    KnowledgeStatus,
    FolderDeleteResponse,
    FolderRequest,
    FolderResponse,
    SearchHit,
    SearchRequest,
    UploadResult,
)
from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_text

T = TypeVar("T")
Result = tuple[T | None, str | None]
_Hits = TypeAdapter(list[SearchHit])


class KnowledgeClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base = f"{base_url}/api/v1/knowledge"

    async def _call(self, method: str, path: str, parse: Any, json: BaseModel | None = None,
                    params: dict[str, Any] | None = None, timeout: float = 15.0,
                    **request: Any) -> Result:
        try:
            res = await self._client.request(
                method, f"{self._base}{path}", params=params, timeout=timeout,
                json=json.model_dump(mode="json") if json else None, **request,
            )
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"
        if res.status_code >= 400:
            return None, error_text(res)
        try:
            return parse(res.json() if res.content else None), None
        except ValidationError as e:
            return None, f"Unexpected response: {e}"

    async def status(self, folder: str = "") -> Result[KnowledgeStatus]:
        return await self._call("GET", "/status", KnowledgeStatus.model_validate, params={"folder": folder})

    async def index(self, folder: str = "", force: bool = False) -> Result[IngestionState]:
        return await self._call("POST", "/index", IngestionState.model_validate,
                                json=IndexRequest(folder=folder, force=force))

    async def chunks(self, path: str) -> Result[FileChunks]:
        return await self._call("GET", "/chunks", FileChunks.model_validate, params={"path": path})

    async def search(self, query: str, sub_path: str | None = None, limit: int = 5) -> Result[list[SearchHit]]:
        return await self._call("POST", "/search", _Hits.validate_python, timeout=60.0,
                                json=SearchRequest(query=query, sub_path=sub_path or None, limit=limit))

    async def upload(self, folder: str, files: list[tuple[str, bytes]]) -> Result[UploadResult]:
        return await self._call(
            "POST", "/files", UploadResult.model_validate, timeout=120.0,
            data={"folder": folder},
            files=[("files", (name, content, "application/octet-stream")) for name, content in files],
        )

    async def delete_file(self, path: str) -> str | None:
        _, err = await self._call("DELETE", "/files", lambda _: None, params={"path": path})
        return err

    async def create_folder(self, path: str) -> Result[str]:
        return await self._call("POST", "/folders", lambda body: FolderResponse.model_validate(body).path, json=FolderRequest(path=path))

    async def delete_folder(self, path: str) -> Result[int]:
        return await self._call("DELETE", "/folders", lambda body: FolderDeleteResponse.model_validate(body).removed_from_index,
                                params={"path": path})
