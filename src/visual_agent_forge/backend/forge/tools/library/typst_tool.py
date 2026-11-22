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

`source` is kept next to the document (`<name>.typ`, an old one as a dated
copy): a change is an edit of that file and `template="<name>.typ"`, not
the whole markup written again (a small model shortens it).

markdown_to_pdf makes a PDF of a Markdown file without a model: Typst's
package cmarker (@preview, downloaded once like any package) turns the
Markdown into Typst, so a long draft reaches the PDF word for word instead
of being written anew by a model.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.forge.tools.library.file_write_tool import keep_old_version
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


def _compile(project: ProjectContext, main: Path, root: Path, fmt: str, data: dict[str, Any] | None = None,
             what: str = "the document") -> bytes | list[bytes]:
    """Typst on `main` inside `root`, with the skill's fonts and packages
    and VAF's package cache."""
    import typst  # a 30 MB native module: loaded when a document is rendered

    folder = skill_folder(project)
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
        return compiler.compile(format=fmt)
    except typst.TypstError as err:
        text = _error_text(err)
        if "download package" in text:
            text += (
                "\n@preview packages are downloaded once from packages.typst.org; without internet, "
                f"put the package into skills/{SKILL}/packages/local/<name>/<version>/ and import it as @local."
            )
        raise ValueError(f"Typst could not render {what}:\n{text}") from err
    except RuntimeError as err:  # e.g. a package that could not be downloaded
        raise ValueError(f"Typst could not render {what}: {err}") from err


def _keep_source(target: Path, source: str) -> Path | None:
    """`<name>.typ` beside the document; an older different one as a dated
    copy. None when the same source is there already."""
    path = target.with_suffix(".typ")
    if path.exists():
        if path.read_text(encoding="utf-8") == source:
            return path
        keep_old_version(path)
    path.write_text(source, encoding="utf-8")
    return path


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
        "markup; it is kept as <name>.typ, change that file and render it as template). Images or data "
        "files the document uses go into files. A Markdown file becomes a PDF with markdown_to_pdf."
    ),
    data_note="{files: [file names, one per page for SVG/PNG], paths: [workbench/... paths], source}: source the "
              "kept .typ file of a source document (null with a template)",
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
    if bool(template) == bool(source):
        raise ValueError("Give either 'template' (with 'data') or 'source', not both and not neither.")
    name = safe_filename(output_name, fallback="")
    suffix = Path(name).suffix.lower()
    if suffix not in FORMATS:
        raise ValueError(f"output_name must end in .pdf, .svg or .png, not '{output_name}'.")
    if len(files or []) > MAX_FILES:
        raise ValueError(f"At most {MAX_FILES} files per document.")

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
        rendered = _compile(_project, main, root, FORMATS[suffix], data)

    target = session_output_path(_project, _session_id, name)
    written = _outputs(target, rendered)
    kept = _keep_source(target, str(source)) if source else None
    if _json_output:
        return {"files": [p.name for p in written], "paths": [display_path(_project, p) for p in written],
                "source": display_path(_project, kept) if kept else None}
    shown = ", ".join(display_path(_project, p) for p in written)
    pages = f" ({len(written)} pages)" if len(written) > 1 else ""
    # The source by file name only: a path would show it beside the chat
    keep = (f" Its source is kept as {kept.name}: to change the document, edit that file "
            f"(edit_text_file) and render again with template='{kept.name}'.") if kept else ""
    return f"Rendered {shown}{pages}.{keep}"


# --- Markdown to PDF ----------------------------------------------------------------

CMARKER = "0.1.10"  # Typst's package for CommonMark (MIT), made for Typst 0.15
MARKDOWN_SUFFIXES = {".md", ".markdown", ".txt"}
_IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_HTML_IMAGE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
MARKDOWN_MAIN = f"""#import "@preview/cmarker:{CMARKER}"
#set page(paper: "a4", margin: 2.2cm, numbering: "1")
#set text(lang: "{{lang}}", size: 11pt)
#show link: set text(fill: rgb("#1a5fb4"))
#show heading: set block(above: 1.4em, below: 0.8em)
#cmarker.render(read("document.md"), raw-typst: false,
  scope: (image: (source, ..args) => image(source, ..args)))
"""


def _markdown_images(project: ProjectContext, session_id: str, markdown_file: Path, text: str,
                     root: Path) -> str:
    """Images the Markdown names, copied into Typst's folder under short
    names; one that cannot be found (or a web address) becomes its alt
    text, so a missing picture does not stop the document. Raw HTML
    images are left out the same way."""
    count = 0

    def local(path: str) -> Path | None:
        candidate = (markdown_file.parent / path)
        for name in (display_path(project, candidate), path):
            try:
                return resolve_input_path(project, session_id, name)
            except (FileNotFoundError, PermissionError, ValueError):
                continue
        return None

    def replace(match: re.Match) -> str:
        nonlocal count
        alt, target = match.group(1), match.group(2)
        found = None if re.match(r"[a-z]+://", target, re.IGNORECASE) else local(target)
        if found is None:
            return f"*[{alt or 'image'}]*"
        count += 1
        name = f"image-{count}{found.suffix.lower()}"
        shutil.copy2(found, root / name)
        return f"![{alt}]({name})"

    text = _IMAGE.sub(replace, text)
    return _HTML_IMAGE.sub("", text)


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="markdown_to_pdf",
    description=(
        "Makes a PDF of a Markdown file from the work or knowledge folder, word for word and without "
        "rewriting it: headings, lists, tables, code, links and the file's images, A4 with page numbers. "
        "For a draft, a blueprint, a dossier or a saved flow result; to change the text, edit the "
        "Markdown file and make the PDF again."
    ),
    data_note="{path, pages}",
)
def markdown_to_pdf(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="The Markdown file, e.g. 'blueprint.md'")],
    output_name: Annotated[
        str | None, Field(default=None, description="File name of the PDF; default: the Markdown file's name with .pdf")
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    import pymupdf

    from visual_agent_forge.backend.services.knowledge import language

    markdown_file = resolve_input_path(_project, _session_id, file_path, extensions=MARKDOWN_SUFFIXES)
    name = safe_filename(output_name or f"{markdown_file.stem}.pdf", fallback="")
    if Path(name).suffix.lower() != ".pdf":
        raise ValueError(f"output_name must end in .pdf, not '{output_name}'.")
    text = markdown_file.read_text(encoding="utf-8", errors="replace")
    # Hyphenation and quotation marks follow the text's language
    lang = language.detect(text) or "en"
    with tempfile.TemporaryDirectory(prefix="vaf-markdown-") as tmp:
        root = Path(tmp)
        (root / "document.md").write_text(_markdown_images(_project, _session_id, markdown_file, text, root),
                                          encoding="utf-8")
        main = root / MAIN
        main.write_text(MARKDOWN_MAIN.replace("{lang}", lang), encoding="utf-8")
        rendered = _compile(_project, main, root, "pdf", what=f"'{markdown_file.name}'")
    target = session_output_path(_project, _session_id, name)
    written = _outputs(target, rendered)[0]
    with pymupdf.open(stream=written.read_bytes(), filetype="pdf") as doc:
        pages = doc.page_count
    path = display_path(_project, written)
    if _json_output:
        return {"path": path, "pages": pages}
    return f"Made {path} ({pages} page{'s' if pages != 1 else ''}) from {display_path(_project, markdown_file)}."

