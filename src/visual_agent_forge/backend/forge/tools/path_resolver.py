"""
Visual Agent Forge - Tool Path Resolver
=======================================
The only place where tools turn a path given by the LLM into a file on disk.
Every tool that reads or writes files must use these helpers.

Rules (relative to the project's workbench folder):
- A job works in its session folder ``workbench/<session_id>``. Loop
  iterations of flows use sub-sessions (``workbench/<session>/<loop>_<i>``).
- A sub-agent (``run_sub_agent``) works on behalf of its caller: its chat
  history lives in ``<session>/sub_<id>``, but for files it uses the
  caller's session folder, with the caller's rights (e.g. an image in a
  sub-folder, or a shared spreadsheet it updates in place).
- Reading is allowed
  - anywhere inside the session folder (including sub-folders), and
  - for files directly inside a parent session folder or the workbench root
    (shared inputs of a flow), but not in their other sub-folders, so
    sibling sub-sessions cannot see each other's files.
- Writing a *new* file always goes to the session folder itself; an
  *existing* readable file is updated in place.
- Paths are resolved (``..`` and symlinks included) before they are
  checked, so nothing outside the workbench can be reached.
- Filing (``move_file``, ``list_files``) also reaches the project's own
  folders (e.g. ``ablage/``, ``inbox/``, ``knowledge/``), but never the
  folders that define what runs (agents, tasks, skills, flows, scripts)
  nor anything hidden (``.forge`` with the database and the work folders,
  ``.git``, ``.env``).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from pathlib import Path

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import settings

MAX_FILE_SIZE_MB = 50

# Control characters and characters not allowed in file names on Windows
_UNSAFE_FILENAME_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*]+')


def check_file_limits(path: Path) -> None:
    """Raises if the file does not exist or exceeds MAX_FILE_SIZE_MB."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found: '{path.name}'.")
    if path.stat().st_size > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise ValueError(f"File '{path.name}' exceeds the size limit of {MAX_FILE_SIZE_MB} MB.")


def workbench_root(project: ProjectContext) -> Path:
    return Path(project.workbench_dir).resolve()


_SUB_AGENT_SESSION = re.compile(r"^sub_[0-9a-f]{8}$")


def file_session_id(session_id: str) -> str:
    """The session whose folder a job works in: sub-agents
    ('<session>/sub_<id>', nested ones too) use their caller's folder."""
    parts = str(session_id or "").split("/")
    while len(parts) > 1 and _SUB_AGENT_SESSION.match(parts[-1]):
        parts.pop()
    return "/".join(parts)


def session_dir(project: ProjectContext, session_id: str, create: bool = False) -> Path:
    """The folder a session works in inside the workbench (optionally
    created); for sub-agents the caller's folder (see file_session_id).

    Raises PermissionError for session ids that would leave the workbench
    (absolute paths, '..') or point at the workbench root itself.
    """
    root = workbench_root(project)
    if not session_id or Path(session_id).is_absolute():
        raise PermissionError(f"Invalid session id '{session_id}'.")
    directory = (root / file_session_id(session_id)).resolve()
    if directory == root or not directory.is_relative_to(root):
        raise PermissionError(f"Session '{session_id}' lies outside the workbench.")
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    return directory


def safe_filename(name: str, fallback: str = "file") -> str:
    """A plain file name from untrusted input (LLM arguments, mail headers,
    URLs): directories are dropped, characters that are invalid in file
    names are replaced, leading/trailing dots and spaces removed."""
    base = Path(str(name or "").replace("\\", "/")).name
    base = _UNSAFE_FILENAME_CHARS.sub("_", base).strip(" .")
    return base[:200] or fallback


def _ancestors(project: ProjectContext, session_id: str) -> tuple[Path, list[Path]]:
    """(session folder, [session folder, parent session folders..., workbench root])."""
    root = workbench_root(project)
    current = session_dir(project, session_id)
    chain = [current]
    while current != root:
        current = current.parent
        chain.append(current)
    return chain[0], chain


def _is_allowed_read_path(candidate: Path, own_dir: Path, ancestors: list[Path]) -> bool:
    if not candidate.is_file():
        return False
    if candidate.is_relative_to(own_dir):
        return True
    # Parent sessions / workbench root: only files directly inside them
    return any(candidate.parent == parent for parent in ancestors[1:])


def resolve_read_path(_project: ProjectContext, _session_id: str, file_path: str, check_size: bool = True) -> Path:
    """Finds a readable file for a path given by the LLM.

    Tried in order: the path relative to the session folder, then relative to
    each parent folder up to the workbench root; if the path has folders and
    was not found, its file name alone in the same places; finally the path
    relative to the workbench root (or as absolute path). Only candidates
    that pass the read rules are returned.

    Raises FileNotFoundError if no permitted file matches, ValueError if the
    file is too large (unless check_size is off: moving needs no limit).
    """
    if not str(file_path or "").strip():
        raise FileNotFoundError("No file path given.")
    own_dir, ancestors = _ancestors(_project, _session_id)
    raw_path = Path(str(file_path).strip())

    candidates: list[Path] = []
    for search_dir in ancestors:
        candidates.append(search_dir / raw_path)
        if raw_path.name != str(raw_path):
            candidates.append(search_dir / raw_path.name)
    candidates.append(raw_path if raw_path.is_absolute() else ancestors[-1] / raw_path)

    for candidate in candidates:
        resolved = candidate.resolve()
        if _is_allowed_read_path(resolved, own_dir, ancestors):
            if check_size:
                check_file_limits(resolved)
            return resolved

    raise FileNotFoundError(
        f"File '{file_path}' not found or not accessible from session '{_session_id}'."
    )


def resolve_input_path(
    _project: ProjectContext,
    _session_id: str,
    file_path: str,
    extensions: set[str] | None = None,
    max_mb: float = MAX_FILE_SIZE_MB,
) -> Path:
    """A file a tool reads as input: from the session hierarchy (see
    resolve_read_path) or from anywhere in the project's knowledge folder,
    which is shared by all sessions.

    `extensions` (lower case, with dot) restricts the file type; `max_mb`
    can lower the size limit for expensive formats (e.g. images for OCR).
    """
    try:
        path = resolve_read_path(_project, _session_id, file_path)
    except FileNotFoundError:
        path = _resolve_knowledge_path(_project, file_path)

    if extensions and path.suffix.lower() not in extensions:
        raise ValueError(
            f"Unsupported file type '{path.suffix or '(none)'}' for '{path.name}'. "
            f"Allowed: {', '.join(sorted(extensions))}."
        )
    if path.stat().st_size > max_mb * 1024 * 1024:
        raise ValueError(f"File '{path.name}' exceeds the size limit of {max_mb:g} MB.")
    return path


def _resolve_knowledge_path(project: ProjectContext, file_path: str) -> Path:
    knowledge = Path(project.knowledge_dir).resolve()
    raw_path = Path(str(file_path).strip())
    candidates = [raw_path] if raw_path.is_absolute() else [knowledge / raw_path]
    if raw_path.parts and raw_path.parts[0] == knowledge.name:
        # "knowledge/docs/a.pdf": the folder name given as part of the path
        candidates.append(knowledge.parent / raw_path)
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.is_file() and resolved.is_relative_to(knowledge):
            check_file_limits(resolved)
            return resolved
    raise FileNotFoundError(
        f"File '{file_path}' not found in the session folders or the knowledge folder."
    )


def display_path(project: ProjectContext, path: Path) -> str:
    """Path as shown to the LLM/user: relative to the workbench or knowledge
    folder instead of an absolute server path."""
    for label, base in (("workbench", project.workbench_dir), ("knowledge", project.knowledge_dir)):
        base_path = Path(base).resolve()
        if path.is_relative_to(base_path):
            return f"{label}/{path.relative_to(base_path).as_posix()}"
    return path.name


def resolve_write_path(_project: ProjectContext, _session_id: str, file_path: str) -> Path:
    """Target for writing: an existing readable file is updated in place, a
    new file is created in the session folder (under its plain file name)."""
    try:
        return resolve_read_path(_project, _session_id, file_path)
    except FileNotFoundError:
        pass

    own_dir = session_dir(_project, _session_id, create=True)
    name = safe_filename(file_path, fallback="")
    if not name:
        raise PermissionError(f"Invalid file name '{file_path}'.")
    target = (own_dir / name).resolve()
    if not target.is_relative_to(own_dir):
        raise PermissionError(f"Access denied: '{file_path}' lies outside the session folder.")
    return target


def copy_on_write_path(_project: ProjectContext, _session_id: str, source: Path) -> Path:
    """Where to save a changed version of `source`: in place if it belongs
    to the session, otherwise a copy with the same name in the session
    folder. Files of parent sessions, the workbench root (shared inputs,
    possibly used by parallel loop iterations) and the knowledge folder are
    never modified. Later reads by name find the session's copy first."""
    own_dir = session_dir(_project, _session_id, create=True)
    if source.resolve().is_relative_to(own_dir):
        return source
    return own_dir / source.name


def session_output_path(_project: ProjectContext, _session_id: str, filename: str) -> Path:
    """A new output file (e.g. an export) in the session folder; an existing
    file of the same name in the session folder is replaced."""
    name = safe_filename(filename, fallback="")
    if not name:
        raise PermissionError(f"Invalid file name '{filename}'.")
    return session_dir(_project, _session_id, create=True) / name


def unique_path(directory: Path, filename: str) -> Path:
    """directory/filename, or directory/name_1.ext, name_2.ext... if taken."""
    target = directory / filename
    stem, suffix = target.stem, target.suffix
    counter = 1
    while target.exists():
        target = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return target


# --- filing: the project's own folders ---------------------------------------------------

def _definition_folders() -> set[str]:
    """Moving a file in or out of these would change what runs."""
    return {settings.AGENTS_DIRNAME, settings.TASKS_DIRNAME, settings.SKILLS_DIRNAME,
            settings.FLOWS_DIRNAME, settings.SCRIPTS_DIRNAME}


def project_root(project: ProjectContext) -> Path:
    return Path(project.path).resolve()


def filing_relative(project: ProjectContext, path: Path) -> Path | None:
    """The path relative to the project if filing may touch it (see the
    module docstring), else None. Checked after resolving, so a symbolic
    link into agents/ or out of the project does not count."""
    root = project_root(project)
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        return None
    relative = resolved.relative_to(root)
    if any(part.startswith(".") for part in relative.parts):
        return None
    # macOS and Windows find 'Agents/' (and on Windows 'agents./') as agents/
    if relative.parts and relative.parts[0].casefold().rstrip(". ") in {
            name.casefold() for name in _definition_folders()}:
        return None
    return relative


def project_folder(project: ProjectContext, folder: str, create: bool = False) -> Path:
    """A folder of the project for filing ('.' or '' = the project itself,
    for listing). PermissionError for a folder filing may not touch,
    FileNotFoundError for a missing one (unless created)."""
    raw = str(folder or "").strip().replace("\\", "/").rstrip("/") or "."
    root = project_root(project)
    target = Path(raw) if Path(raw).is_absolute() else root / raw
    relative = filing_relative(project, target)
    if relative is None:
        inbox = raw.replace("\\", "/").startswith(".forge/inbox")
        raise PermissionError(
            f"Folder '{folder}' is not one of the project's own folders. Write a folder relative to the "
            "project folder, e.g. 'ablage' or 'ablage/2026' ('.' is the project folder itself); VAF's own "
            f"folders ({', '.join(sorted(_definition_folders()))}) and hidden ones (.forge, .git) are left out."
            + (" New files in .forge/inbox are a folder trigger's job (folder: <name in the inbox>)."
               if inbox else ""))
    resolved = target.resolve()
    if create and resolved != root:
        resolved.mkdir(parents=True, exist_ok=True)
    if not resolved.is_dir():
        raise FileNotFoundError(f"Folder '{folder}' not found in the project.{_folders_near(project, resolved)}")
    return resolved


def _folders_near(project: ProjectContext, missing: Path) -> str:
    """The folders of the nearest parent that exists: a wrong example value
    ('knowledge/berufung' for 'knowledge/Berufung') is fixed by reading them."""
    root = project_root(project)
    parent = missing.parent
    while parent != root and not parent.is_dir() and root in parent.parents:
        parent = parent.parent
    if not parent.is_dir():
        return ""
    names = sorted(p.name for p in parent.iterdir() if p.is_dir() and filing_relative(project, p) is not None)
    if not names:
        return ""
    where = "the project" if parent == root else f"'{filing_display(project, parent)}'"
    more = f" and {len(names) - 12} more" if len(names) > 12 else ""
    return f" Folders in {where}: {', '.join(names[:12])}{more}."


def resolve_filing_source(project: ProjectContext, session_id: str, file_path: str) -> tuple[Path, bool]:
    """The file to move or copy, and whether it may be moved.

    A path with folders is first looked up in the project ('ablage/a.pdf',
    'knowledge/docs/b.pdf'); otherwise, and as a fallback, the session's
    read rules apply. Files of the session folder and of the project's
    folders may be moved; shared inputs (parent sessions, the workbench
    root) only copied, as they are never modified.
    """
    raw = Path(str(file_path or "").strip().replace("\\", "/"))
    if not str(raw).strip() or str(raw) == ".":
        raise FileNotFoundError("No file path given.")
    candidate = raw if raw.is_absolute() else project_root(project) / raw
    if (len(raw.parts) > 1 or raw.is_absolute()) and candidate.is_file() and filing_relative(project, candidate):
        return candidate.resolve(), True
    try:
        path = resolve_read_path(project, session_id, str(raw), check_size=False)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"File '{file_path}' not found in the session folders or the project's folders.") from None
    return path, path.is_relative_to(session_dir(project, session_id))


def filing_display(project: ProjectContext, path: Path) -> str:
    """A filed path as the model and the user see it: relative to the
    project ('ablage/rechnungen/a.pdf'), work folder files as display_path."""
    relative = filing_relative(project, path)
    return relative.as_posix() if relative is not None else display_path(project, path)
