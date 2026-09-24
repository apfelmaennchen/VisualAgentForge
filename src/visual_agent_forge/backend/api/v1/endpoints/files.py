"""Files of a project for the UI: definition files (agents, tasks, flows,
skills; Markdown only), knowledge files and a session's workbench files."""

import shutil
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Body,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.forge.tools.path_resolver import session_dir
from visual_agent_forge.backend.schemas.files import FileType, UploadResponse
from visual_agent_forge.backend.schemas.project import ProjectContext

router = APIRouter()


def _base_dir(file_type: FileType, project: ProjectContext, session_id: str | None) -> Path:
    """The folder a file type may touch: a definition folder, knowledge/, or
    the workbench (a session's folder, the same one its tools use)."""
    if file_type == FileType.WORKBENCH and session_id:
        try:
            return session_dir(project, session_id)
        except PermissionError as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    return Path(getattr(project, f"{file_type.value}_dir")).resolve()


def _get_target_file_path(
    file_type: FileType,
    filename: str,
    project: ProjectContext,
    sub_path: str | None = None,
    session_id: str | None = None,
) -> tuple[Path, Path]:
    """(target file, project root). The target must stay inside its file
    type's folder: '../.env' under agents/ or the workbench is refused (it
    used to be checked against the project folder only, which let the API
    read and write .env and .forge/)."""
    base_dir = _base_dir(file_type, project, session_id)
    safe_filename = Path(filename).name
    if not safe_filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename provided.")
    target_dir = base_dir / Path(sub_path).relative_to(Path(sub_path).anchor) if sub_path else base_dir
    target_path = (target_dir / safe_filename).resolve()
    if not target_path.is_relative_to(base_dir):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Path traversal detected.")
    return target_path, Path(project.path).resolve()


def _log_change(file_type: FileType, project: ProjectContext, path: Path, action: str) -> None:
    """Agents, tasks, flows and skills: which file changed when (git has
    the change itself). Work files of sessions are content, not logged."""
    if file_type != FileType.WORKBENCH:
        relative = path.relative_to(Path(project.path).resolve()).as_posix()
        logger.info(f"{relative} {action} ({project.slug}).")


def _validate_extension(file_type: FileType, filename: str) -> None:
    """Enforce .md file constraints for non-workbench file types."""
    if file_type != FileType.WORKBENCH and not filename.lower().endswith(".md"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only '.md' markdown files are allowed for {file_type.value}.",
        )


@router.get("/{file_type}", response_model=list[str])
async def list_markdown_files(file_type: FileType, project: CurrentProject) -> list[str]:
    """Lists the .md files of a definition folder (agents, tasks, flows,
    skills) as paths relative to that folder, e.g. for selectors in editors."""
    if file_type in (FileType.WORKBENCH, FileType.KNOWLEDGE):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Listing is only available for definition folders, not '{file_type.value}'.",
        )
    base_dir = Path(getattr(project, f"{file_type.value}_dir"))
    if not base_dir.is_dir():
        return []
    return sorted(p.relative_to(base_dir).as_posix() for p in base_dir.rglob("*.md") if p.is_file())


@router.post("/{file_type}", response_model=UploadResponse)
async def upload_file(
    file_type: FileType,
    project: CurrentProject,
    file: Annotated[UploadFile, File()],
    sub_path: Annotated[str | None, Form()] = None,
    session_id: Annotated[str | None, Form()] = None,
):
    """Upload a new file using multipart form-data."""
    filename = Path(file.filename).name
    _validate_extension(file_type, filename)

    target_path, project_root = _get_target_file_path(
        file_type=file_type,
        filename=filename,
        project=project,
        sub_path=sub_path,
        session_id=session_id,
    )

    target_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with target_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save file: {str(e)}",
        )
    finally:
        await file.close()

    return UploadResponse(
        filename=filename,
        file_type=file_type,
        relative_path=str(target_path.relative_to(project_root)),
        absolute_path=str(target_path),
        project_id=str(project.id),
        session_id=session_id,
    )


@router.get("/{file_type}/{filename:path}")
async def download_file(
    file_type: FileType,
    project: CurrentProject,
    filename: str,
    session_id: Annotated[str | None, Query()] = None,
):
    """Download a file by filename/path."""
    file_path_obj = Path(filename)
    actual_filename = file_path_obj.name
    sub_path = str(file_path_obj.parent) if file_path_obj.parent != Path(".") else None

    target_path, _ = _get_target_file_path(
        file_type=file_type,
        filename=actual_filename,
        project=project,
        sub_path=sub_path,
        session_id=session_id,
    )

    if not target_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File '{filename}' not found in {file_type.value}.",
        )

    media_type = "text/markdown" if target_path.suffix == ".md" else "application/octet-stream"

    return FileResponse(
        path=target_path,
        filename=target_path.name,
        media_type=media_type,
    )


@router.put("/{file_type}/{filename:path}", response_model=UploadResponse)
async def update_file_content(
    file_type: FileType,
    project: CurrentProject,
    filename: str,
    content: Annotated[str, Body(media_type="text/plain")],
    session_id: Annotated[str | None, Query()] = None,
):
    """Directly create or overwrite raw text/markdown content.

    Ideal for saving edits made in GUI code editors.
    """
    file_path_obj = Path(filename)
    actual_filename = file_path_obj.name
    sub_path = str(file_path_obj.parent) if file_path_obj.parent != Path(".") else None

    _validate_extension(file_type, actual_filename)

    target_path, project_root = _get_target_file_path(
        file_type=file_type,
        filename=actual_filename,
        project=project,
        sub_path=sub_path,
        session_id=session_id,
    )

    target_path.parent.mkdir(parents=True, exist_ok=True)

    existed = target_path.exists()
    try:
        target_path.write_text(content, encoding="utf-8")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update file: {str(e)}",
        )
    _log_change(file_type, project, target_path, "saved" if existed else "created")

    return UploadResponse(
        filename=actual_filename,
        file_type=file_type,
        relative_path=str(target_path.relative_to(project_root)),
        absolute_path=str(target_path),
        project_id=str(project.id),
        session_id=session_id,
    )


@router.delete("/{file_type}/{filename:path}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_type: FileType,
    project: CurrentProject,
    filename: str,
    session_id: Annotated[str | None, Query()] = None,
):
    """Delete a file from the server."""
    file_path_obj = Path(filename)
    actual_filename = file_path_obj.name
    sub_path = str(file_path_obj.parent) if file_path_obj.parent != Path(".") else None

    target_path, _ = _get_target_file_path(
        file_type=file_type,
        filename=actual_filename,
        project=project,
        sub_path=sub_path,
        session_id=session_id,
    )

    if not target_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File '{filename}' not found in {file_type.value}.",
        )

    try:
        target_path.unlink()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete file: {str(e)}",
        )
    _log_change(file_type, project, target_path, "deleted")

    return Response(status_code=status.HTTP_204_NO_CONTENT)