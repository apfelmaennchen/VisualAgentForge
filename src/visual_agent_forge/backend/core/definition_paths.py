"""
Visual Agent Forge - Definition files in sub-folders
====================================================
Agents, tasks and flows may sit in sub-folders of agents/, tasks/ and
flows/ (e.g. tasks/arbeitszeugnis/zeugnis_form_pruefen.md), so a project
can keep together what belongs together. The id stays the file name
without `.md`: a flow says `task_id: zeugnis_form_pruefen` wherever the
file is, and moving a file between folders breaks no reference. Ids are
therefore unique per folder tree; of two files with the same name the one
nearer the top (then the first in name order) counts, and the other is
logged.

Folders starting with "." or "_" are left out (backups, drafts).
"""

from __future__ import annotations

from pathlib import Path

from visual_agent_forge.backend.core.logger import logger


def _hidden(path: Path, root: Path) -> bool:
    return any(part.startswith((".", "_")) for part in path.relative_to(root).parts[:-1])


def _ordered(root: Path) -> list[Path]:
    """The .md files below root, nearest first, then by path."""
    files = [p for p in root.rglob("*.md") if p.is_file() and not _hidden(p, root)]
    return sorted(files, key=lambda p: (len(p.relative_to(root).parts), p.relative_to(root).as_posix()))


def stem_of(path: Path, suffixes: tuple[str, ...] = ()) -> str:
    """The id of a file: its name without `.md` (and an extra suffix such as
    `.task` or `.flow`)."""
    stem = path.name.removesuffix(".md")
    for suffix in suffixes:
        stem = stem.removesuffix(suffix)
    return stem


def files_by_id(root: Path, suffixes: tuple[str, ...] = ()) -> dict[str, Path]:
    """Every definition file below root by its id; the first one counts."""
    root = Path(root)
    if not root.is_dir():
        return {}
    found: dict[str, Path] = {}
    for path in _ordered(root):
        stem = stem_of(path, suffixes)
        if stem in found:
            logger.warning(f"'{path.relative_to(root).as_posix()}' has the same id as "
                           f"'{found[stem].relative_to(root).as_posix()}' and is ignored; rename one of them.")
            continue
        found[stem] = path
    return found


def find(root: Path, definition_id: str, suffixes: tuple[str, ...] = ()) -> Path | None:
    """The file of an id below root, or None. An id is a name, not a path:
    '../x' or 'sub/x' finds nothing."""
    clean = (definition_id or "").removesuffix(".md")
    for suffix in suffixes:
        clean = clean.removesuffix(suffix)
    if not clean or "/" in clean or "\\" in clean or clean.startswith("."):
        return None
    root = Path(root)
    # The usual case without walking the tree: a file directly in root
    for name in (f"{clean}.md", *(f"{clean}{suffix}.md" for suffix in suffixes)):
        direct = root / name
        if direct.is_file():
            return direct
    return files_by_id(root, suffixes).get(clean)


def relative_name(root: Path, path: Path) -> str:
    """The path below root as the file API takes it, e.g. 'arbeitszeugnis/x.md'."""
    return Path(path).relative_to(Path(root)).as_posix()


def folder_of(root: Path, path: Path) -> str:
    """The sub-folder a file sits in ('' directly in root), for grouping."""
    parent = Path(path).parent.relative_to(Path(root)).as_posix()
    return "" if parent == "." else parent
