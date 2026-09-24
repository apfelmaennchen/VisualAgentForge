"""
Visual Agent Forge - Knowledge Router
=====================================
The project's knowledge base: index status of the files in knowledge/,
(re)indexing in the background with progress, the chunks of a file and the
hybrid search (vector + full text) with the scores of both halves.
"""

from __future__ import annotations

import asyncio

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_db
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.services.knowledge.knowledge_service import KnowledgeService
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    IngestionBusy,
    KnowledgePathError,
    create_folder,
    delete_file,
    delete_folder,
    file_chunks,
    ingestion_tracker,
    knowledge_status,
    save_uploads,
)
from visual_agent_forge.schemas.knowledge import (
    FileChunks,
    FolderDeleteResponse,
    FolderRequest,
    FolderResponse,
    IndexRequest,
    IngestionState,
    KnowledgeStatus,
    SearchHit,
    SearchRequest,
    UploadResult,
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
        rows = KnowledgeService(db_session=db).search_hybrid(
            query=req.query, sub_path=req.sub_path, limit=req.limit
        )
    except Exception as exc:  # typically: the embeddings model is not available
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"Search failed: {exc}") from exc
    return [SearchHit.model_validate(row) for row in rows]


# ---------------------------------------------------------------------------
# Files and folders
# ---------------------------------------------------------------------------


def _path_error(exc: Exception) -> HTTPException:
    if isinstance(exc, IngestionBusy):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/files", response_model=UploadResult, summary="Upload files into a folder of knowledge/")
async def upload_files(
    project: CurrentProject,
    files: Annotated[list[UploadFile], File()],
    folder: Annotated[str, Form()] = "",
) -> UploadResult:
    """Existing files are replaced; nothing is indexed yet (POST /index)."""
    contents = [(f.filename or "", await f.read()) for f in files]
    try:
        return await asyncio.to_thread(save_uploads, project, folder, contents)
    except (KnowledgePathError, IngestionBusy) as exc:
        raise _path_error(exc) from exc


@router.delete("/files", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a file and its index entries")
async def remove_file(project: CurrentProject, path: str = Query(...)) -> None:
    try:
        await asyncio.to_thread(delete_file, project, path)
    except (KnowledgePathError, IngestionBusy) as exc:
        raise _path_error(exc) from exc


@router.post("/folders", response_model=FolderResponse, status_code=status.HTTP_201_CREATED,
             summary="Create a folder in knowledge/")
async def add_folder(req: FolderRequest, project: CurrentProject) -> FolderResponse:
    try:
        return FolderResponse(path=await asyncio.to_thread(create_folder, project, req.path))
    except KnowledgePathError as exc:
        raise _path_error(exc) from exc


@router.delete("/folders", response_model=FolderDeleteResponse,
               summary="Delete a folder with its files and their index entries")
async def remove_folder(project: CurrentProject, path: str = Query(...)) -> FolderDeleteResponse:
    try:
        return FolderDeleteResponse(removed_from_index=await asyncio.to_thread(delete_folder, project, path))
    except (KnowledgePathError, IngestionBusy) as exc:
        raise _path_error(exc) from exc
