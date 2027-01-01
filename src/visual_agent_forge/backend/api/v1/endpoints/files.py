"""The project's file system for the UI, in one place: definition files
(agents, tasks, flows, skills; Markdown only), knowledge files and folders,
a session's work files and folders. Knowledge files go through the
knowledge service, so the search index stays in step (a deleted file leaves
it, nothing changes while an indexing run is on). The other APIs are JSON
only."""

import asyncio
import shutil
from datetime import datetime, timezone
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

from visual_agent_forge.backend.core import definition_paths
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.forge.tools.path_resolver import session_dir
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import knowledge_status
from visual_agent_forge.backend.services.knowledge.knowledge_status import IngestionBusy, KnowledgePathError
from visual_agent_forge.schemas.files import (
    FileEntry,
    FileType,
    FolderListing,
    FolderDeleteResponse,
    FolderRequest,
    FolderResponse,
    UploadResponse,
)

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


def _builtin_file(file_type: FileType, filename: str) -> Path | None:
    """The built-in flow or task of that name, if VAF ships one (read when
    the project has no copy of it; saving writes the copy)."""
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.services.flows.flow_loader_service import BUILTIN_FLOWS_DIR

    folder = {FileType.FLOWS: BUILTIN_FLOWS_DIR, FileType.TASKS: task_loader.BUILTIN_TASKS_DIR}.get(file_type)
    if folder is None or Path(filename).name != filename:
        return None
    path = folder / filename
    return path if path.is_file() else None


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


def _knowledge_error(exc: Exception) -> HTTPException:
    if isinstance(exc, IngestionBusy):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))


# --- previews (before the file routes: '/preview/…' is no file type) ------------

PREVIEW_TYPES = {".pdf", ".png", ".jpg", ".jpeg", ".svg"}
PREVIEW_DPI = 110
IMAGE_MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}


def render_preview(path: Path, page: int) -> tuple[bytes, str, int]:
    """(image bytes, media type, page count): a PDF page as PNG, an image
    as it is."""
    suffix = path.suffix.lower()
    if suffix != ".pdf":
        return path.read_bytes(), IMAGE_MEDIA[suffix], 1
    import pymupdf

    with pymupdf.open(path) as document:
        count = document.page_count
        if not 1 <= page <= count:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Page {page} does not exist; the document has {count}.")
        return document[page - 1].get_pixmap(dpi=PREVIEW_DPI).tobytes("png"), "image/png", count


@router.get("/preview/{file_type}/{filename:path}", summary="A document page or an image to show",
            responses={200: {"content": {"image/png": {}}, "description": "The page count is in X-Page-Count."}})
async def preview_file(
    file_type: FileType,
    project: CurrentProject,
    filename: str,
    session_id: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> Response:
    """For the inspector: page `page` of a PDF as PNG, or a PNG, JPEG or SVG
    as it is, from the work or knowledge folder (same path rules as the
    download)."""
    if file_type not in (FileType.WORKBENCH, FileType.KNOWLEDGE):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Previews are for work and knowledge files.")
    relative = Path(filename)
    target, _ = _get_target_file_path(
        file_type=file_type, filename=relative.name, project=project,
        sub_path=str(relative.parent) if relative.parent != Path(".") else None, session_id=session_id,
    )
    if target.suffix.lower() not in PREVIEW_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"No preview for '{target.suffix}' files (PDF, PNG, JPEG, SVG).")
    if not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"File '{filename}' not found.")
    content, media_type, pages = await asyncio.to_thread(render_preview, target, page)
    # An SVG may hold JavaScript (a model can write one); opened on its own
    # in the browser it would run on VAF's address: the sandbox stops it
    return Response(content=content, media_type=media_type,
                    headers={"X-Page-Count": str(pages), "Content-Security-Policy": "sandbox"})


# --- folders (before the file routes: '/folders/…' is no file type) ------------


@router.post("/folders/{file_type}", response_model=FolderResponse, status_code=status.HTTP_201_CREATED,
             summary="Create a folder in knowledge/ or a session's work folder")
async def create_folder(
    file_type: FileType,
    req: FolderRequest,
    project: CurrentProject,
    session_id: Annotated[str | None, Query()] = None,
) -> FolderResponse:
    if file_type == FileType.KNOWLEDGE:
        try:
            return FolderResponse(path=await asyncio.to_thread(knowledge_status.create_folder, project, req.path))
        except KnowledgePathError as exc:
            raise _knowledge_error(exc) from exc
    base = _folder_base(file_type, project, session_id)
    target = _inside(base, req.path)
    if target.exists():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"'{req.path}' exists already.")
    target.mkdir(parents=True)
    return FolderResponse(path=target.relative_to(base).as_posix())


@router.delete("/folders/{file_type}", response_model=FolderDeleteResponse,
               summary="Delete a folder with its files (knowledge: and their index entries)")
async def delete_folder(
    file_type: FileType,
    project: CurrentProject,
    path: Annotated[str, Query()],
    session_id: Annotated[str | None, Query()] = None,
) -> FolderDeleteResponse:
    if file_type == FileType.KNOWLEDGE:
        try:
            removed = await asyncio.to_thread(knowledge_status.delete_folder, project, path)
        except (KnowledgePathError, IngestionBusy) as exc:
            raise _knowledge_error(exc) from exc
        return FolderDeleteResponse(removed_from_index=removed)
    target = _inside(_folder_base(file_type, project, session_id), path)
    if not target.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"No folder '{path}'.")
    shutil.rmtree(target)
    return FolderDeleteResponse()


def _folder_base(file_type: FileType, project: ProjectContext, session_id: str | None) -> Path:
    """Folders are for knowledge/ and a session's work folder; definitions
    are single files in their folders."""
    if file_type != FileType.WORKBENCH:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Folders exist in knowledge/ and in the work folder.",
        )
    # Without a session: the whole work folder (the file browser's paths)
    base = _base_dir(file_type, project, session_id)
    base.mkdir(parents=True, exist_ok=True)
    return base


def _inside(base: Path, path: str) -> Path:
    """A folder below `base` (never `base` itself or outside it)."""
    relative = Path(str(path or "").replace("\\", "/").strip("/"))
    target = (base / relative).resolve()
    if target == base or not target.is_relative_to(base) or any(p.startswith(".") for p in relative.parts):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"'{path}' is not a valid folder.")
    return target


# --- listing (before the file routes: '/list/…' is no file type) -----------------

BROWSABLE = (FileType.WORKBENCH, FileType.KNOWLEDGE)
HIDDEN = {"__pycache__", "node_modules"}


def list_folder(base: Path, path: str) -> tuple[str, list[FileEntry], bool]:
    """(clean path, entries, exists) of a folder below `base`; hidden names
    (starting with '.') are left out and never listed into."""
    relative = Path(str(path or "").replace("\\", "/").strip("/"))
    if any(part in ("..", "") or part.startswith(".") for part in relative.parts):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"'{path}' is not a valid folder.")
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"'{path}' is not a valid folder.")
    clean = relative.as_posix() if relative.parts else ""
    if not target.is_dir():
        return clean, [], False
    entries = []
    for child in target.iterdir():
        if child.name.startswith(".") or child.name in HIDDEN or child.is_symlink():
            continue
        stat = child.stat()
        is_dir = child.is_dir()
        entries.append(FileEntry(
            name=child.name,
            path=(relative / child.name).as_posix(),
            is_dir=is_dir,
            size=sum(1 for c in child.iterdir() if not c.name.startswith(".")) if is_dir else stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc),
        ))
    entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
    return clean, entries, True


@router.get("/list/{file_type}", response_model=FolderListing, summary="The files and folders of a folder")
async def list_files(
    file_type: FileType,
    project: CurrentProject,
    path: Annotated[str, Query()] = "",
) -> FolderListing:
    """For the file browser: one folder of the work folder (all sessions'
    folders, '' is the workbench itself) or of knowledge/. Paths are
    relative to that area, as the download, preview and delete routes take
    them without session_id."""
    if file_type not in BROWSABLE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Browsing is for work and knowledge files.")
    base = _base_dir(file_type, project, None)
    clean, entries, exists = await asyncio.to_thread(list_folder, base, path)
    return FolderListing(area=file_type, path=clean, entries=entries, exists=exists)


# Ids the definition files are found by, and the suffix an id may carry
_DEFINITION_SUFFIXES = {FileType.AGENTS: (), FileType.TASKS: (".task",), FileType.FLOWS: (".flow",)}


@router.get("/ids/{file_type}", response_model=dict[str, str], summary="Definition files by their id")
async def definition_files_by_id(file_type: FileType, project: CurrentProject) -> dict[str, str]:
    """Agents, tasks or flows: id → path below the folder (e.g.
    'zeugnis_pruefer' → 'arbeitszeugnis/zeugnis_pruefer.md'). Files may sit in
    sub-folders; the id is the file name, the first file of a name counts."""
    if file_type not in _DEFINITION_SUFFIXES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Ids are for agents, tasks and flows.")
    base_dir = Path(getattr(project, f"{file_type.value}_dir"))
    found = await asyncio.to_thread(definition_paths.files_by_id, base_dir, _DEFINITION_SUFFIXES[file_type])
    ids = {key: definition_paths.relative_name(base_dir, path) for key, path in found.items()}
    # Built-in flows and tasks the project has no copy of (their copy would go to the top)
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.services.flows.flow_loader_service import builtin_flow_files

    shipped = {FileType.FLOWS: list(builtin_flow_files()), FileType.TASKS: task_loader.builtin_task_ids()}
    return {**{key: f"{key}.md" for key in shipped.get(file_type, [])}, **ids}


# --- files ------------------------------------------------------------------------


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
    source_url: Annotated[str | None, Form()] = None,
):
    """Upload a new file using multipart form-data; one of that name is
    replaced. Knowledge files: any type (only some are indexed), in the
    folder `sub_path`; nothing is indexed yet. `source_url`: where the
    file came from, kept as its source (a placeholder for it ends; a URL
    that has another file already is refused). With it, or over a file
    that has a URL, a file of that name from another source stays and the
    upload gets a free name."""
    filename = Path(file.filename or "").name
    if file_type == FileType.KNOWLEDGE:
        content = await file.read()
        await file.close()
        try:
            if source_url and source_url.strip():
                result = await asyncio.to_thread(
                    knowledge_status.upload_from, project, sub_path or "", filename, content, source_url)
            else:
                result = await asyncio.to_thread(
                    knowledge_status.save_uploads, project, sub_path or "", [(filename, content)])
        except (KnowledgePathError, IngestionBusy) as exc:
            raise _knowledge_error(exc) from exc
        return UploadResponse(
            filename=Path(result.saved[0]).name, file_type=file_type,
            relative_path=f"{Path(project.knowledge_dir).name}/{result.saved[0]}",
            project_id=str(project.id), replaced=bool(result.replaced),
            beside=f"{Path(project.knowledge_dir).name}/{result.beside[0]}" if result.beside else None,
        )
    _validate_extension(file_type, filename)

    target_path, project_root = _get_target_file_path(
        file_type=file_type,
        filename=filename,
        project=project,
        sub_path=sub_path,
        session_id=session_id,
    )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    replaced = target_path.is_file()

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
        relative_path=target_path.relative_to(project_root).as_posix(),
        project_id=str(project.id),
        session_id=session_id,
        replaced=replaced,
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

    if not target_path.is_file() and not sub_path:
        target_path = _builtin_file(file_type, actual_filename) or target_path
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
        relative_path=target_path.relative_to(project_root).as_posix(),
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
    """Delete a file from the server; a knowledge file also leaves the index
    (also one that is only left in the index)."""
    if file_type == FileType.KNOWLEDGE:
        try:
            await asyncio.to_thread(knowledge_status.delete_file, project, filename)
        except (KnowledgePathError, IngestionBusy) as exc:
            raise _knowledge_error(exc) from exc
        return Response(status_code=status.HTTP_204_NO_CONTENT)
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