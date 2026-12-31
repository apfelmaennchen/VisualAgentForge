"""Sub-client for /api/v1/knowledge: index status, indexing, chunks and
search. Uploading, deleting and folders: FilesClient (file type 'knowledge')."""

from __future__ import annotations

from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from visual_agent_forge.schemas.knowledge import (
    WEB_FOLDER,
    AddWebPageRequest,
    AddWebPageResponse,
    AddWorkFileRequest,
    AddWorkFileResponse,
    FileChunks,
    FileMetadata,
    FilePathRequest,
    IndexRequest,
    IngestionState,
    KnowledgeStatus,
    MoveFileRequest,
    MoveFileResponse,
    SaveMetadataRequest,
    SearchHit,
    SearchRequest,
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

    async def add_work_file(self, path: str, folder: str = "") -> Result[AddWorkFileResponse]:
        """Copies a work file into knowledge/ and starts indexing it."""
        return await self._call("POST", "/add-work-file", AddWorkFileResponse.model_validate, timeout=60.0,
                                json=AddWorkFileRequest(path=path, folder=folder))

    async def add_web_page(self, url: str, folder: str = WEB_FOLDER) -> Result[AddWebPageResponse]:
        """Loads a web page into knowledge/ and starts indexing it."""
        return await self._call("POST", "/web", AddWebPageResponse.model_validate, timeout=90.0,
                                json=AddWebPageRequest(url=url, folder=folder))

    async def move_file(self, path: str, folder: str) -> Result[MoveFileResponse]:
        """Moves a knowledge file into another folder, index entries along."""
        return await self._call("POST", "/move", MoveFileResponse.model_validate, timeout=30.0,
                                json=MoveFileRequest(path=path, folder=folder))

    async def save_metadata(self, req: SaveMetadataRequest) -> Result[FileMetadata]:
        """A file's title, authors, year, … and URL; ends its needs-attention."""
        return await self._call("PUT", "/metadata", FileMetadata.model_validate, json=req)

    async def metadata_checked(self, path: str) -> Result[None]:
        """A file needing attention was looked at and is fine."""
        return await self._call("POST", "/metadata/checked", lambda _: None, json=FilePathRequest(path=path))

    async def remove_placeholder(self, url: str) -> Result[None]:
        return await self._call("DELETE", "/placeholders", lambda _: None, params={"url": url})

    async def status(self, folder: str = "") -> Result[KnowledgeStatus]:
        return await self._call("GET", "/status", KnowledgeStatus.model_validate, params={"folder": folder})

    async def index(self, folder: str = "", force: bool = False) -> Result[IngestionState]:
        return await self._call("POST", "/index", IngestionState.model_validate,
                                json=IndexRequest(folder=folder, force=force))

    async def chunks(self, path: str) -> Result[FileChunks]:
        return await self._call("GET", "/chunks", FileChunks.model_validate, params={"path": path})

    async def search(
        self, query: str, sub_path: str | None = None, limit: int = 5, rerank: bool = False,
        rerank_with: str = "model",
    ) -> Result[list[SearchHit]]:
        # Reranking waits for its model (it may still have to be loaded)
        return await self._call("POST", "/search", _Hits.validate_python, timeout=300.0 if rerank else 60.0,
                                json=SearchRequest(query=query, sub_path=sub_path or None, limit=limit, rerank=rerank,
                                                   rerank_with=rerank_with))
