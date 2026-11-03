"""
Visual Agent Forge - Typst Tool
===============================
Renders documents with Typst (PDF, SVG or PNG) into the session's work
folder: an invoice, a CV, a letter, a chart. The compiler is the `typst`
Python package, in-process; no LaTeX, no server.

Two ways in, for models of any size:

- `template` + `data`: a template of the skill `typst_documents`
  (skills/typst_documents/templates/<name>.typ) filled from JSON. The model
  only gathers the data; the layout is done. Templates read it with
  `json(bytes(sys.inputs.data))`.
- `source`: Typst markup written by the model, for anything else.

Where files come from (Typst reads only inside its root folder, a fresh
temporary one per call):

- the template folder of the skill (the template, its includes, a logo);
- `files`: images or data from the work or knowledge folder, found with
  path_resolver and copied in under their plain names;
- fonts from the skill's `fonts/` folder, besides Typst's own and the
  system's fonts;
- packages: `@local/...` from the skill's `packages/` folder
  (packages/local/<name>/<version>/typst.toml), `@preview/...` downloaded
  once from packages.typst.org into VAF's cache (settings.TYPST_PACKAGE_CACHE),
  shared by all projects and used offline afterwards.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    resolve_input_path,
    safe_filename,
    session_output_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.tools import ToolCategory

SKILL = "typst_documents"
FORMATS = {".pdf": "pdf", ".svg": "svg", ".png": "png"}
MAIN = "main.typ"
MAX_FILES = 20
MAX_ERROR_LINES = 12


def skill_folder(project: ProjectContext) -> Path | None:
    """The folder of the skill typst_documents (the project's own copy, or
    a built-in one), None if the project has none."""
    skills_dir = Path(project.skills_dir)
    skill = skill_loader.get_skill_by_name(SKILL, skills_dir)
    if skill is None or not skill_loader.is_named(skill, SKILL):
        return None
    return skill_loader.skill_folder(skill, skills_dir)


def list_templates(project: ProjectContext) -> list[str]:
    folder = skill_folder(project)
    templates = folder / "templates" if folder else None
    if not templates or not templates.is_dir():
        return []
    return sorted(p.stem for p in templates.glob("*.typ") if not p.name.startswith("_"))


def _template_file(project: ProjectContext, session_id: str, template: str) -> Path:
    """A template by name from the skill, or a .typ file of the work or
    knowledge folder (the user's own)."""
    name = str(template).strip()
    if name.lower().endswith(".typ"):
        return resolve_input_path(project, session_id, name, extensions={".typ"})
    folder = skill_folder(project)
    candidate = folder / "templates" / f"{safe_filename(name)}.typ" if folder else None
    if candidate and candidate.is_file():
        return candidate
    known = list_templates(project)
    raise FileNotFoundError(
        f"No template '{name}'. "
        + (f"Templates: {', '.join(known)}." if known else f"The project has no skill '{SKILL}' with templates.")
    )


def _error_text(err: Exception) -> str:
    """Typst's diagnostic with its hints, short enough for a small model."""
    lines = [str(getattr(err, "diagnostic", "") or getattr(err, "message", "") or err).strip()]
    lines += [f"hint: {h}" for h in getattr(err, "hints", None) or []]
    lines += [str(t) for t in (getattr(err, "trace", None) or [])[:3]]
    text = "\n".join(line for line in lines if line)
    return "\n".join(text.splitlines()[:MAX_ERROR_LINES])


def _outputs(target: Path, rendered: bytes | list[bytes]) -> list[Path]:
    """PDF: one file. SVG/PNG: one file per page (name-1.png, name-2.png, ...)."""
    pages = rendered if isinstance(rendered, list) else [rendered]
    if len(pages) == 1:
        target.write_bytes(pages[0])
        return [target]
    paths = []
    for number, page in enumerate(pages, start=1):
        path = target.with_name(f"{target.stem}-{number}{target.suffix}")
        path.write_bytes(page)
        paths.append(path)
    return paths


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="render_typst",
    description=(
        "Renders a document with Typst into the session's work folder: PDF, SVG or PNG (the "
        "extension of output_name decides). Either template + data (a template of the skill "
        "typst_documents filled from JSON: invoice, cv, letter, chart, ...) or source (Typst "
        "markup). Images or data files the document uses go into files."
    ),
    data_note="{files: [file names, one per page for SVG/PNG], paths: [workbench/... paths]}",
)
def render_typst(
    _project: ProjectContext,
    _session_id: str,
    output_name: Annotated[str, Field(description="File name of the result, e.g. 'invoice-2026-017.pdf' (.pdf, .svg or .png)")],
    template: Annotated[
        str | None,
        Field(default=None, description="Template name from the skill typst_documents, e.g. 'invoice', or a .typ file of the work folder"),
    ] = None,
    data: Annotated[
        dict[str, Any] | None,
        Field(default=None, description="The template's data as a JSON object (see the template's example in the skill)"),
    ] = None,
    source: Annotated[
        str | None,
        Field(default=None, description="Typst markup of the whole document, instead of a template"),
    ] = None,
    files: Annotated[
        list[str] | None,
        Field(default=None, description="Files from the work or knowledge folder the document uses, e.g. ['logo.png']; used by their plain names"),
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    import typst  # a 30 MB native module: loaded when a document is rendered

    if bool(template) == bool(source):
        raise ValueError("Give either 'template' (with 'data') or 'source', not both and not neither.")
    name = safe_filename(output_name, fallback="")
    suffix = Path(name).suffix.lower()
    if suffix not in FORMATS:
        raise ValueError(f"output_name must end in .pdf, .svg or .png, not '{output_name}'.")
    if len(files or []) > MAX_FILES:
        raise ValueError(f"At most {MAX_FILES} files per document.")

    folder = skill_folder(_project)
    with tempfile.TemporaryDirectory(prefix="vaf-typst-") as tmp:
        root = Path(tmp)
        if template:
            template_path = _template_file(_project, _session_id, template)
            # The whole template folder: includes, shared styles, a logo
            shutil.copytree(template_path.parent, root, dirs_exist_ok=True)
            main = root / template_path.name
        else:
            main = root / MAIN
            main.write_text(str(source), encoding="utf-8")
        for file_name in files or []:
            path = resolve_input_path(_project, _session_id, file_name)
            shutil.copy2(path, root / path.name)

        fonts = folder / "fonts" if folder else None
        packages = folder / "packages" if folder else None
        settings.TYPST_PACKAGE_CACHE.mkdir(parents=True, exist_ok=True)
        try:
            compiler = typst.Compiler(
                str(main),
                root=str(root),
                font_paths=[str(fonts)] if fonts and fonts.is_dir() else [],
                sys_inputs={"data": json.dumps(data or {}, ensure_ascii=False, default=str)},
                package_path=str(packages) if packages and packages.is_dir() else None,
                package_cache_path=str(settings.TYPST_PACKAGE_CACHE),
            )
            rendered = compiler.compile(format=FORMATS[suffix])
        except typst.TypstError as err:
            text = _error_text(err)
            if "download package" in text:
                text += (
                    "\n@preview packages are downloaded once from packages.typst.org; without internet, "
                    f"put the package into skills/{SKILL}/packages/local/<name>/<version>/ and import it as @local."
                )
            raise ValueError(f"Typst could not render the document:\n{text}") from err
        except RuntimeError as err:  # e.g. a package that could not be downloaded
            raise ValueError(f"Typst could not render the document: {err}") from err

    target = session_output_path(_project, _session_id, name)
    written = _outputs(target, rendered)
    if _json_output:
        return {"files": [p.name for p in written], "paths": [display_path(_project, p) for p in written]}
    shown = ", ".join(display_path(_project, p) for p in written)
    pages = f" ({len(written)} pages)" if len(written) > 1 else ""
    return f"Rendered {shown}{pages}."
