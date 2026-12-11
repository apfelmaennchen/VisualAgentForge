"""
Visual Agent Forge - Example packs
==================================
A new project gets the core of the project template (the agents for chat
and Trico); the examples come as packs on request (Mail, Documents,
Decisions …), at creation or later with `vaf examples add`.

templates/examples.yaml names per pack only what a user would choose: its
flows, agents and skills. What they use is found from the files: a flow's
agents, tasks, sub-flows and scripts, an agent's skills, a delegating
skill's agents. So a pack cannot be incomplete, and a new file in the
template needs no list. A delegating skill (`agents:` in its frontmatter)
that is only reached through an agent's list is left out: it belongs to the
pack of the agent it hands work to (vaf_default lists delegate_email; the
core must not pull in the mail pack). Agents run without a skill they list
but the project lacks.

`.forge/examples.json` in the project keeps per file the hash it had when it
was added. `update` replaces a file only if it still has that hash (you did
not change it); a changed file is reported and kept, unless forced.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from visual_agent_forge.backend.core import agent_loader, definition_paths
from visual_agent_forge.backend.core.frontmatter import frontmatter_parts
from visual_agent_forge.config import settings

MANIFEST = settings.TEMPLATES_DIR.parent / "examples.yaml"
RECORD = Path(".forge") / "examples.json"


def manifest() -> dict[str, Any]:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))


def packs() -> dict[str, dict[str, Any]]:
    """The packs by name, without the core."""
    return manifest().get("packs") or {}


def listed() -> dict[str, dict[str, Any]]:
    """The packs a user is offered: without the hidden ones (still added and
    updated by name, e.g. a pack not part of the release)."""
    return {name: pack for name, pack in packs().items() if not pack.get("hidden")}


def _frontmatter(path: Path) -> dict[str, Any]:
    parts = frontmatter_parts(path.read_text(encoding="utf-8"))
    return (yaml.safe_load(parts[0]) or {}) if parts else {}


def _skill_dir(name: str) -> Path | None:
    """A skill's folder (skills may sit in sub-folders, e.g. arbeitszeugnis/)."""
    root = settings.TEMPLATES_DIR / settings.SKILLS_DIRNAME
    return next((p.parent for p in sorted(root.rglob("SKILL.md")) if p.parent.name == name), None)


def _walk_steps(value: Any, found: dict[str, set[str]]) -> None:
    """Every agent_id, task_id, flow_ref and script in a flow's steps, at
    any depth (loops, conditions)."""
    if isinstance(value, dict):
        for key, kind in (("agent_id", "agents"), ("task_id", "tasks"), ("flow_ref", "flows"), ("script", "scripts")):
            if isinstance(value.get(key), str):
                found[kind].add(value[key])
        for item in value.values():
            _walk_steps(item, found)
    elif isinstance(value, list):
        for item in value:
            _walk_steps(item, found)


@dataclass
class Selection:
    """Template files (relative paths) of a pack or the core, and names the
    template does not have (a typo in the manifest)."""

    files: set[str] = field(default_factory=set)
    missing: list[str] = field(default_factory=list)


def resolve(entry: dict[str, Any]) -> Selection:
    """The template files of a pack (or the core) with everything they use."""
    root = settings.TEMPLATES_DIR
    todo = {kind: set(entry.get(kind) or []) for kind in ("agents", "tasks", "skills", "flows", "scripts")}
    chosen_skills = set(todo["skills"])
    done: dict[str, set[str]] = {kind: set() for kind in todo}
    selection = Selection(files={f for f in entry.get("files") or [] if (root / f).exists()})
    selection.missing += [f"file {f}" for f in entry.get("files") or [] if not (root / f).exists()]
    while any(todo[kind] - done[kind] for kind in todo):
        for kind in todo:
            for name in sorted(todo[kind] - done[kind]):
                done[kind].add(name)
                if kind == "skills":
                    folder = _skill_dir(name)
                    if not folder:
                        selection.missing.append(f"skill {name}")
                        continue
                    delegates_to = _frontmatter(folder / "SKILL.md").get("agents") or []
                    if delegates_to and name not in chosen_skills:
                        continue
                    selection.files |= {p.relative_to(root).as_posix() for p in folder.rglob("*")
                                        if p.is_file() and "__pycache__" not in p.parts}
                    todo["agents"] |= set(delegates_to)
                    continue
                if kind == "scripts":
                    # An inline script (in the flow file) has no file of its own
                    path = root / "scripts" / f"{name}.py"
                    if path.is_file():
                        selection.files.add(path.relative_to(root).as_posix())
                    continue
                if kind == "agents" and agent_loader.is_builtin(name):
                    continue  # ships with VAF (vaf_builder, trico), not a project file
                dirname = {"agents": settings.AGENTS_DIRNAME, "tasks": "tasks", "flows": "flows"}[kind]
                found_file = definition_paths.find(root / dirname, name)
                if not found_file:
                    selection.missing.append(f"{kind[:-1]} {name}")
                    continue
                selection.files.add(found_file.relative_to(root).as_posix())
                meta = _frontmatter(found_file)
                if kind == "agents":
                    todo["skills"] |= {s for s in meta.get("skills") or [] if s != "*"}
                elif kind == "flows":
                    found: dict[str, set[str]] = {"agents": set(), "tasks": set(), "flows": set(), "scripts": set()}
                    _walk_steps(meta.get("steps"), found)
                    for key, names in found.items():
                        todo[key] |= names
    return selection


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record(project_dir: Path) -> dict[str, Any]:
    path = Path(project_dir) / RECORD
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"packs": [], "files": {}}


def _save_record(project_dir: Path, record: dict[str, Any]) -> None:
    path = Path(project_dir) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")


@dataclass
class Result:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # changed in the project: not replaced
    unchanged: int = 0


def _entries(names: list[str], with_core: bool) -> list[tuple[str, dict[str, Any]]]:
    all_packs = packs()
    unknown = [n for n in names if n not in all_packs]
    if unknown:
        # Hidden packs are added by name but not offered, here neither
        raise ValueError(f"Unknown example pack(s): {', '.join(unknown)}. Packs: {', '.join(listed())}.")
    return ([("core", manifest()["core"])] if with_core else []) + [(n, all_packs[n]) for n in names]


def _target(project_dir: Path, rel: str) -> Path:
    """Where a template file goes: `workbench/...` (work files such as an
    example contact list, not knowledge to search) into the project's
    workbench under .forge, everything else as it is."""
    first, _, rest = rel.partition("/")
    if first == settings.WORKBENCH_DIRNAME and rest:
        return project_dir / settings.FORGE_DIRNAME / settings.WORKBENCH_DIRNAME / rest
    return project_dir / rel


def install(project_dir: Path, names: list[str], with_core: bool = False, force: bool = False) -> Result:
    """Adds packs (and the core, for a new project) to a project, or brings
    them up to date: a file you did not change since it was added is
    replaced by the template's; a changed one is kept and reported (force:
    replaced too). Nothing is deleted."""
    project_dir, root = Path(project_dir), settings.TEMPLATES_DIR
    record, result = _record(project_dir), Result()
    # A file several packs use (the core's vaf_default, found again from a
    # pack's flow) is handled and reported once
    seen: set[str] = set()
    for name, entry in _entries(names, with_core):
        selection = resolve(entry)
        if selection.missing:
            raise ValueError(f"Pack '{name}' names what the template does not have: {', '.join(selection.missing)}.")
        for rel in sorted(selection.files - seen):
            seen.add(rel)
            source, target = root / rel, _target(project_dir, rel)
            new = _hash(source)
            if not target.exists():
                result.added.append(rel)
            elif _hash(target) == new:
                result.unchanged += 1
                record["files"][rel] = new
                continue
            elif _hash(target) == record["files"].get(rel) or force:
                result.updated.append(rel)
            else:
                result.kept.append(rel)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            record["files"][rel] = new
        if name != "core" and name not in record["packs"]:
            record["packs"].append(name)
    _save_record(project_dir, record)
    return result


def installed(project_dir: Path) -> list[str]:
    return list(_record(project_dir).get("packs") or [])
