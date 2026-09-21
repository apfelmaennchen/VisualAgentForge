from pathlib import Path

from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_FILE_SIZE_MB = 50


def check_file_limits(path: Path) -> None:
    """Verifies file existence and checks against maximum allowed file size."""
    if not path.exists():
        raise FileNotFoundError(f"File not found at path '{path}'.")
    if (path.stat().st_size / (1024 * 1024)) > MAX_FILE_SIZE_MB:
        raise ValueError(f"File '{path.name}' exceeds maximum size limit of {MAX_FILE_SIZE_MB} MB.")


def _is_allowed_read_path(candidate: Path, session_dir: Path, ancestors: list[Path]) -> bool:
    """
    Validates if a resolved candidate file path is permitted for reading:
    - ALLOWED: Inside session_dir or any of its subfolders.
    - ALLOWED: Located directly inside parent session directories or root workbench.
    - BLOCKED: Inside sibling sub-sessions or unpermitted sub-folders.
    """
    if not (candidate.exists() and candidate.is_file()):
        return False

    # 1. Full access within current session_dir and its subdirectories
    if candidate.is_relative_to(session_dir):
        return True

    # 2. Restricted access: Must be directly inside a parent directory in the ancestor chain
    # (ancestors[1:] contains parent session directories up to root workbench)
    for parent_dir in ancestors[1:]:
        if candidate.parent == parent_dir:
            return True

    return False


def resolve_read_path(_project: ProjectContext, _session_id: str, file_path: str) -> Path:
    """
    Hierarchical path resolution for reading files:
    1. Checks current sub-session path (workbench/<session>/<sub-session>/<file_path>) and subfolders
    2. Walks UP parent session directories up to root workbench, allowing files directly in those folders
    3. Blocks reading from any sibling or unpermitted sub-folders
    """
    workbench_dir = Path(_project.workbench_dir).resolve()
    session_dir = (workbench_dir / _session_id).resolve()

    if not session_dir.is_relative_to(workbench_dir):
        raise ValueError(f"Session directory '{session_dir}' must be inside workbench '{workbench_dir}'.")

    # Build ancestor chain from session_dir up to workbench_dir
    # e.g., [workbench/session/sub-session, workbench/session, workbench]
    ancestors: list[Path] = []
    curr = session_dir
    while curr != workbench_dir:
        ancestors.append(curr)
        curr = curr.parent
    ancestors.append(workbench_dir)

    raw_path = Path(file_path)

    # 1. Search sequentially through the ancestor hierarchy
    for search_dir in ancestors:
        candidate = (search_dir / raw_path).resolve()
        if _is_allowed_read_path(candidate, session_dir, ancestors):
            check_file_limits(candidate)
            return candidate

        # Fallback by filename if raw_path contained subpath components
        if raw_path.name != str(raw_path):
            candidate_by_name = (search_dir / raw_path.name).resolve()
            if _is_allowed_read_path(candidate_by_name, session_dir, ancestors):
                check_file_limits(candidate_by_name)
                return candidate_by_name

    # 2. Direct absolute or relative path fallback within workbench boundary
    candidate_direct = (workbench_dir / raw_path).resolve() if not raw_path.is_absolute() else raw_path.resolve()
    if _is_allowed_read_path(candidate_direct, session_dir, ancestors):
        check_file_limits(candidate_direct)
        return candidate_direct

    raise FileNotFoundError(
        f"File '{file_path}' not found or access denied in permitted session hierarchy for '{_session_id}'."
    )


def resolve_write_path(_project: ProjectContext, _session_id: str, file_path: str) -> Path:
    """
    Path resolution for writing/updating files:
    1. If the file ALREADY EXISTS within the permitted read hierarchy (sub-session,
       parent sessions, or root workbench), return its path for in-place updates.
    2. If the file is NEW, restrict creation strictly to the specific sub-session directory
       (workbench/<_session_id>/<filename>).
    """
    # 1. Check if updating an existing file in the allowed read hierarchy
    try:
        existing_path = resolve_read_path(_project, _session_id, file_path)
        return existing_path
    except FileNotFoundError:
        # File does not exist anywhere in the permitted hierarchy -> Treat as new file creation
        pass

    # 2. New file creation: Force creation strictly inside current session_dir
    workbench_dir = Path(_project.workbench_dir).resolve()
    session_dir = (workbench_dir / _session_id).resolve()

    if not session_dir.is_relative_to(workbench_dir):
        raise PermissionError(
            f"Access denied: Target session directory '{session_dir}' lies outside workbench scope."
        )

    # Ensure current session directory exists on disk
    session_dir.mkdir(parents=True, exist_ok=True)

    filename = Path(file_path).name
    target_path = (session_dir / filename).resolve()

    # Double-check boundary safety for new file target
    if not (target_path.is_relative_to(session_dir) and target_path.is_relative_to(workbench_dir)):
        raise PermissionError(
            f"Access denied: Target path '{target_path}' lies outside assigned session scope '{session_dir}'."
        )

    return target_path
