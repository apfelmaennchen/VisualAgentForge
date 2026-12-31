"""
Visual Agent Forge - Knowledge Router
=====================================
The project's knowledge base: index status of the files in knowledge/,
(re)indexing in the background with progress, the chunks of a file and the
hybrid search (vector + full text) with the scores of both halves. JSON
only: uploading, deleting and folders are file system work, in the file
API (/api/v1/files/knowledge), which keeps the index in step.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.knowledge import (
    file_metadata,
    knowledge_service,
    placeholders,
    reranker,
    sources,
    web_import,
)
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    IngestionBusy,
    KnowledgePathError,
    add_work_file,
    file_chunks,
    ingestion_tracker,
    knowledge_status,
    move_file,
)
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import (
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

router = APIRouter()


@router.get("/status", response_model=KnowledgeStatus, summary="Files of a folder with their index status")
async def get_status(project: CurrentProject, folder: str = Query(default="")) -> KnowledgeStatus:
    try:
        return await asyncio.to_thread(knowledge_status, project, folder)
    except KnowledgePathError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/index",
    response_model=IngestionState,
    status_code=status.HTTP_202_ACCEPTED,
    summary="(Re)index a folder in the background",
)
async def start_indexing(req: IndexRequest, project: CurrentProject) -> IngestionState:
    """New and changed files are indexed, unchanged ones skipped (all with
    `force`), files deleted from disk leave the index. 409 while running."""
    try:
        return ingestion_tracker.start(project, req.folder, req.force)
    except KnowledgePathError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except IngestionBusy as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/add-work-file",
    response_model=AddWorkFileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Copy a work file into knowledge/ and index it in the background",
)
async def add_work_file_endpoint(req: AddWorkFileRequest, project: CurrentProject) -> AddWorkFileResponse:
    try:
        result, indexing = await asyncio.to_thread(add_work_file, project, req.path, req.folder)
    except KnowledgePathError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return AddWorkFileResponse(path=result.saved[0], replaced=bool(result.replaced), indexing=indexing)


@router.post(
    "/web",
    response_model=AddWebPageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Load a web page into knowledge/ (with its headings) and index it in the background",
)
async def add_web_page(req: AddWebPageRequest, project: CurrentProject) -> AddWebPageResponse:
    try:
        page, result, indexing = await asyncio.to_thread(web_import.add, project, req.url, req.folder)
    except (ValueError, PermissionError, KnowledgePathError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:  # network: unreachable, timeout, too large
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"Could not load the page: {exc}") from exc
    return AddWebPageResponse(path=result.saved[0], title=page.title, source=page.url, wikipedia=page.wikipedia,
                              characters=len(page.markdown), replaced=bool(result.replaced), indexing=indexing)


@router.post("/move", response_model=MoveFileResponse,
             summary="Move a file into another folder, with its index entries and source URL")
async def move_file_endpoint(req: MoveFileRequest, project: CurrentProject) -> MoveFileResponse:
    try:
        return MoveFileResponse(path=await asyncio.to_thread(move_file, project, req.path, req.folder))
    except KnowledgePathError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except IngestionBusy as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.put("/metadata", response_model=FileMetadata,
            summary="Save a file's title, authors, year, where it appeared and URL; ends its needs-attention")
async def save_metadata(req: SaveMetadataRequest, project: CurrentProject) -> FileMetadata:
    try:
        return await asyncio.to_thread(file_metadata.save, project, req)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/metadata/checked", status_code=status.HTTP_204_NO_CONTENT,
             summary="A file needing attention was looked at and is fine")
async def metadata_checked(req: FilePathRequest, project: CurrentProject) -> None:
    try:
        await asyncio.to_thread(file_metadata.checked, project, req.path)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/placeholders", status_code=status.HTTP_204_NO_CONTENT,
               summary="Remove the placeholder of a source not loaded")
async def remove_placeholder(project: CurrentProject, url: str = Query(...)) -> None:
    if not await asyncio.to_thread(placeholders.remove, project, url):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"No placeholder for {url}.")


@router.get("/index", response_model=IngestionState | None, summary="State of the (last) indexing run")
async def get_indexing(project: CurrentProject) -> IngestionState | None:
    return ingestion_tracker.get(project.id)


@router.get("/chunks", response_model=FileChunks, summary="The chunks of one file")
async def get_chunks(project: CurrentProject, path: str = Query(...)) -> FileChunks:
    try:
        return await asyncio.to_thread(file_chunks, project, path)
    except KnowledgePathError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/search", response_model=list[SearchHit], summary="Hybrid search, as the agents' tool does it")
def search_knowledge(req: SearchRequest, db: Session = Depends(get_db)) -> list[SearchHit]:
    try:
        if req.rerank:
            candidates = knowledge_service.search_hybrid(
                db, query=req.query, sub_path=req.sub_path, limit=max(req.limit, settings.RERANK_CANDIDATES)
            )
            rows = reranker.by_mode(req.rerank_with)(req.query, candidates, req.limit)
        else:
            rows = knowledge_service.search_hybrid(db, query=req.query, sub_path=req.sub_path, limit=req.limit)
    except Exception as exc:  # typically: the embeddings model is not available
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"Search failed: {exc}") from exc
    urls = sources.of(db, {row["file_path"] for row in rows})
    return [SearchHit.model_validate({**row, "source": urls.get(row["file_path"])}) for row in rows]
