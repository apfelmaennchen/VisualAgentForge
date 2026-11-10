"""
Visual Agent Forge - Files of a Form
====================================
A form field of type `file` (a flow's start form, a review step's form):
the person uploads a file or picks one from the workbench, and the run
gets it in its own work folder, like a folder trigger's file or a chat
attachment. Tools read only the session's files (path_resolver), so a
file picked from another session's folder or from `uploads/` is copied
in; the value becomes its name there.

The person chose the file, not a model: any file of the workbench may be
taken, nothing outside it ('..', symbolic links pointing out are refused).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import shutil
from typing import Any

from visual_agent_forge.backend.forge.tools.path_resolver import session_dir, workbench_root
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flows import FormField, FormFieldType

# Where the start form puts an upload: in the workbench, not yet in a
# session (the run's session folder exists once it starts)
UPLOADS = "uploads"


def take_files(project: ProjectContext, fields: list[Any], values: dict[str, Any],
               session_id: str) -> dict[str, Any]:
    """The values with each `file` field's file in the session's work folder
    and its value the name there; ValueError for a file that is not there."""
    result = dict(values)
    for spec in fields:
        field = spec if isinstance(spec, FormField) else FormField.model_validate(spec)
        value = result.get(field.name)
        if field.type is not FormFieldType.FILE or not value:
            continue
        result[field.name] = _into_session(project, str(value), session_id, field.label or field.name)
    return result


def _into_session(project: ProjectContext, value: str, session_id: str, label: str) -> str:
    folder = session_dir(project, session_id, create=True)
    own = (folder / value).resolve()
    if "/" not in value.replace("\\", "/") and own.is_file() and own.parent == folder:
        return value  # uploaded into this session already (a review step's form)
    root = workbench_root(project)
    source = (root / value).resolve()
    if source == root or not source.is_relative_to(root) or not source.is_file():
        raise ValueError(f"'{label}': no file '{value}' in the workbench.")
    if source.parent == folder:
        return source.name
    target = folder / source.name
    number = 2
    while target.exists():
        target = folder / f"{source.stem} ({number}){source.suffix}"
        number += 1
    shutil.copy2(source, target)
    return target.name

