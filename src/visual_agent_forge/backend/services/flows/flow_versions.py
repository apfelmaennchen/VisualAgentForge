"""
Visual Agent Forge - Flow versions
==================================
Saving a built flow: which files of the project it replaces, which flows
use one of them, the next free name for a new version.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.flow_draft import name_in
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.files import definition_slug
from visual_agent_forge.schemas.flows import FlowProblem, FlowStep


def replaced_files(project: ProjectContext, task_files: list[str], agent_files: list[str],
                   flow_text: str = "") -> list[FlowProblem]:
    """Files of a draft named like files the project has. Used by this flow
    only: they replace them when the draft is taken over (a warning, so the
    person sees it; git keeps the old one). Used by another flow too: an
    error, the change goes into a copy of its own (name_v2); merging the
    two is the person's call after comparing, not a model's. Built into VAF:
    not a flow's to change."""
    own = own_flow_ids(project, flow_text)
    problems = []
    for kind, texts, builtin, find in (
            ("task", task_files, task_loader.is_builtin,
             lambda name: task_loader.task_file(project.tasks_dir, name)),
            ("agent", agent_files, agent_loader.is_builtin,
             lambda name: agent_loader.agent_file(project, name)[1])):
        for text in texts:
            name = name_in(text)
            names = [n for n in dict.fromkeys([name, definition_slug(name or "")]) if n]
            if any(builtin(n) for n in names):
                problems.append(FlowProblem(
                    severity="error", field=f"{kind} file",
                    message=f"'{name}' is {'an' if kind == 'agent' else 'a'} {kind} built into VAF: a flow does not "
                            f"change it. Use it as it is (leave its file out), or give the new {kind} another name."))
                continue
            path = next((p for p in (_found(lambda n=n: find(n)) for n in names) if p is not None), None)
            if path is None:
                continue
            where = path.relative_to(Path(project.path)).as_posix() if path.is_relative_to(Path(project.path)) else path.name
            others = [flow for flow in users_of(project, kind, path.stem) if flow not in own]
            if others:
                copy = next_version(path.stem, lambda n: _found(lambda: find(n)) is not None)
                problems.append(FlowProblem(
                    severity="error", field=f"{kind} file",
                    message=f"{where} is also used by flow {', '.join(repr(f) for f in others)}: changing it would "
                            f"change that flow too. Give the changed {kind} a name of its own, '{copy}' (its file's "
                            f"name: {copy}), and use that in this flow; the person merges them later if they want."))
            else:
                problems.append(FlowProblem(
                    severity="warning", field=f"{kind} file",
                    message=f"The draft's {kind} file replaces {where} when it is taken over (Take over all "
                            f"saves over it; git keeps the old one)."))
    return problems

def users_of(project: ProjectContext, kind: str, name: str) -> list[str]:
    """The project's flows whose steps (nested ones too) name this agent or
    task; Build a flow's own are VAF's and not counted."""
    field_name = "agent_id" if kind == "agent" else "task_id"
    found = []

    def uses(steps: list[FlowStep] | None) -> bool:
        return any(getattr(step, field_name) == name or uses(step.steps) or uses(step.then_steps)
                   or uses(step.else_steps) for step in steps or [])

    for info in FlowLoaderService().list_flow_infos(Path(project.path)):
        if not info.builtin and uses(info.config.steps):
            found.append(info.id)
    return found

def next_version(name: str, taken: Any) -> str:
    """rate_source -> rate_source_v2 (the first one free); rate_source_v2 -> _v3."""
    match = re.fullmatch(r"(.+)_v(\d+)", name)
    base, number = (match.group(1), int(match.group(2)) + 1) if match else (name, 2)
    while taken(f"{base}_v{number}"):
        number += 1
    return f"{base}_v{number}"

def own_flow_ids(project: ProjectContext, flow_text: str) -> set[str]:
    """The flow a draft changes: the project's flow of the draft's name."""
    name = name_in(flow_text or "")
    if not name:
        return set()
    return {info.id for info in FlowLoaderService().list_flow_infos(Path(project.path))
            if info.config.name == name or info.id == definition_slug(name)}

def _found(find: Any) -> Path | None:
    try:
        return find()
    except Exception:
        return None
