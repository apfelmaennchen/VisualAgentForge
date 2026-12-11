"""
Visual Agent Forge - Flow Loader Service
========================================
Loads and parses Flow configuration files (.md files with YAML frontmatter)
into validated FlowConfig schemas. Supports inline script extraction via explicit
tags or function name inference, with pre-execution AST syntax validation.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import yaml
from yaml.error import YAMLError

from visual_agent_forge.backend.core import definition_paths
from visual_agent_forge.backend.core.frontmatter import duplicate_keys, frontmatter_parts, yaml_hint
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.config import PACKAGE_DIR
from visual_agent_forge.schemas.flows import FlowConfig, FlowInfo

# Flows that ship with VAF (Build a flow), as built-in agents and tasks do:
# every project has them and they improve with updates; a project file of
# the same id is a project copy that replaces one
BUILTIN_FLOWS_DIR = PACKAGE_DIR / "builtin_flows"


def builtin_flow_files() -> dict[str, Path]:
    return definition_paths.files_by_id(BUILTIN_FLOWS_DIR, (".flow",))


def is_builtin_flow(flow_id: str) -> bool:
    return flow_id in builtin_flow_files()


class FlowLoaderError(Exception):
    """Raised when loading or parsing a flow configuration fails."""


class FlowNotFoundError(FlowLoaderError):
    """No flow file matches the requested id."""


class ScriptSyntaxError(FlowLoaderError):
    """Raised when an inline script fails AST parsing or interface validation."""


class FlowLoaderService:
    """Service responsible for reading, validating, and extracting inline scripts from Flow definitions."""

    # Matches strictly ```python #script or ```python script=foo
    EXPLICIT_SCRIPT_REGEX = re.compile(
        r"```python[ \t]+(?:#|script=)([\w-]+)[ \t]*\r?\n(.*?)```",
        re.DOTALL | re.IGNORECASE,
    )

    # Matches standard python code blocks without explicit tags
    GENERIC_PYTHON_REGEX = re.compile(
        r"```python[ \t]*\r?\n(.*?)```",
        re.DOTALL | re.IGNORECASE,
    )

    # Matches top-level Python function definitions: a helper defined inside
    # another function (indented) is no script of its own
    FUNC_NAME_REGEX = re.compile(
        r"^def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(",
        re.MULTILINE,
    )

    @classmethod
    def validate_inline_script(cls, script: str, script_code: str, file_path: Path) -> None:
        """
        Validates the Python AST of an inline script block prior to execution.
        """
        try:
            tree = ast.parse(script_code, filename=f"<{file_path.name}#{script}>")
        except SyntaxError as e:
            raise ScriptSyntaxError(
                f"Syntax error in inline script '{script}' ({file_path.name}:{e.lineno}): {e.msg}"
            ) from e

        has_matching_function = any(
            isinstance(node, ast.FunctionDef) and node.name == script
            for node in tree.body
        )

        if not has_matching_function:
            functions_found = [
                node.name for node in tree.body if isinstance(node, ast.FunctionDef)
            ]
            if functions_found:
                logger.warning(
                    "Script '%s' in %s defines functions %s but no entrypoint 'def %s(...)'",
                    script,
                    file_path.name,
                    functions_found,
                    script,
                )

    def _extract_yaml_frontmatter_and_scripts(
        self, text: str, file_path: Path, script_errors: list[str] | None = None
    ) -> tuple[dict[str, Any], dict[str, str], str]:
        """
        Splits YAML frontmatter from Markdown body, extracts & validates inline scripts,
        and returns frontmatter, inline_scripts map, and documentation body.
        `script_errors`: a list to collect syntax errors in (each code block
        once) instead of raising the first: the check then still checks the
        steps, so a builder sees every problem in one round.
        """
        if not text.startswith("---"):
            # Fallback for files without frontmatter delimiter
            raw_data = yaml.safe_load(text) or {}
            return raw_data, {}, text

        parts = frontmatter_parts(text)
        if parts is None:
            raise FlowLoaderError(f"Invalid FLOW.md structure in {file_path}: the frontmatter needs a "
                                  "line '---' before and after it")

        try:
            frontmatter = yaml.safe_load(parts[0]) or {}
        except YAMLError as e:
            raise FlowLoaderError(
                f"Invalid YAML frontmatter syntax in {file_path}:\n{e}{yaml_hint(e)}"
            ) from e

        documentation = parts[1].strip()
        inline_scripts: dict[str, str] = {}

        # 1. First Pass: Extract explicitly tagged code blocks (e.g. ```python #pdate)
        for match in self.EXPLICIT_SCRIPT_REGEX.finditer(documentation):
            script = match.group(1).strip()
            script_code = match.group(2)
            inline_scripts[script] = script_code

        # 2. Second Pass: Scan generic Python blocks for `def function_name(...)`
        for match in self.GENERIC_PYTHON_REGEX.finditer(documentation):
            script_code = match.group(1)
            for fn_match in self.FUNC_NAME_REGEX.finditer(script_code):
                fn_name = fn_match.group(1)
                if fn_name not in inline_scripts:
                    inline_scripts[fn_name] = script_code

        # 3. Third Pass: AST Pre-Parsing & Validation
        broken: set[str] = set()  # code blocks already reported
        for script, script_code in inline_scripts.items():
            if script_errors is None:
                self.validate_inline_script(script, script_code, file_path)
                continue
            if script_code in broken:
                continue
            try:
                self.validate_inline_script(script, script_code, file_path)
            except ScriptSyntaxError as exc:
                broken.add(script_code)
                script_errors.append(str(exc))

        return frontmatter, inline_scripts, documentation

    def load_flow_from_text(self, text: str, flow_ref: str,
                            leave_out: set[str | tuple[Any, ...]] | None = None,
                            script_errors: list[str] | None = None) -> FlowConfig:
        """Parses flow file content that is not (yet) saved, e.g. from the
        editor. Raises pydantic.ValidationError / FlowLoaderError.
        `leave_out`: keys to drop, top-level ones by name, a step's field by
        its error location ('steps', 2, 'steps', 0, 'on_error'): the check's
        second try when only they are invalid. `script_errors`: collect the
        inline scripts' syntax errors there instead of raising the first."""
        pseudo_path = Path(f"{flow_ref}.md")
        raw_data, inline_scripts, documentation = self._extract_yaml_frontmatter_and_scripts(
            text, pseudo_path, script_errors
        )
        for key in leave_out or ():
            if isinstance(key, tuple):
                _pop_path(raw_data, key)
            else:
                raw_data.pop(key, None)
        if "id" not in raw_data and "flow_id" not in raw_data:
            raw_data["id"] = flow_ref
        raw_data.setdefault("name", raw_data["id"])
        raw_data["inline_scripts"] = inline_scripts
        raw_data["documentation"] = documentation
        return _with_duplicates(FlowConfig.model_validate(raw_data), text)

    def load_flow_from_file(self, file_path: Path) -> FlowConfig:
        """
        Loads a flow configuration from a Markdown file with YAML frontmatter (.md / .flow.md).
        Parses and validates inline scripts and attaches them to the FlowConfig.
        """
        if not file_path.exists():
            raise FlowLoaderError(f"Flow file not found: {file_path}")

        try:
            content = file_path.read_text(encoding="utf-8")
            raw_data, inline_scripts, documentation = self._extract_yaml_frontmatter_and_scripts(
                content, file_path
            )

            # Inject flow ID from filename if not explicitly provided in frontmatter
            if "id" not in raw_data and "flow_id" not in raw_data:
                stem = file_path.name.removesuffix(".flow.md").removesuffix(".md")
                raw_data["id"] = stem

            if "name" not in raw_data:
                raw_data["name"] = raw_data["id"]

            raw_data["inline_scripts"] = inline_scripts
            raw_data["documentation"] = documentation

            return _with_duplicates(FlowConfig.model_validate(raw_data), content)
        except Exception as exc:
            logger.error(
                f"Failed to load flow from '{file_path}': {exc}", exc_info=True
            )
            raise FlowLoaderError(
                f"Failed to parse flow definition at '{file_path}': {exc}"
            ) from exc

    def load_flow_from_project(self, project_dir: Path, flow_name: str) -> FlowConfig:
        """
        Locates and loads a flow configuration by name/id within a project's flows directory.
        """
        return self.load_flow_from_file(self.find_flow_file(project_dir, flow_name))

    def find_flow_file(self, project_dir: Path, flow_name: str) -> Path:
        """Resolves a flow id/name to its file inside the project's flows dir."""
        flows_dir = project_dir / "flows"
        # By id, in any sub-folder (definition_paths); "../x" finds nothing
        for folder in (flows_dir, BUILTIN_FLOWS_DIR):
            found = definition_paths.find(folder, flow_name, (".flow",))
            if found is not None:
                return found
        raise FlowNotFoundError(f"Flow '{flow_name}' not found in '{flows_dir}'.")

    def load_flow_by_id(self, flow_id: str, project_dir: Path) -> FlowConfig:
        """Loads a flow configuration by ID/name from the project workspace."""
        return self.load_flow_from_project(project_dir=project_dir, flow_name=flow_id)

    def load_flow(self, flow_id: str, project_dir: Path) -> FlowConfig:
        """Alias for load_flow_by_id."""
        return self.load_flow_by_id(flow_id=flow_id, project_dir=project_dir)

    @staticmethod
    def flow_ref_for(file_path: Path) -> str:
        """The addressable flow id: file name without .flow.md / .md.
        The file is the identity of a flow (the frontmatter 'id' is kept as
        metadata but may differ)."""
        return file_path.name.removesuffix(".flow.md").removesuffix(".md")

    def list_flow_infos(self, project_dir: Path) -> list[FlowInfo]:
        """Lists all valid flows of a project with their addressable id, the
        built-in ones it has no copy of too. Files that fail to parse are
        skipped (and logged)."""
        flows_dir = project_dir / "flows"
        infos: list[FlowInfo] = []
        for file_path in self._flow_files(flows_dir):
            try:
                config = self.load_flow_from_file(file_path)
            except Exception as exc:
                logger.warning(f"Skipping invalid flow file '{file_path}': {exc}")
                continue
            infos.append(self._info(file_path, config, flows_dir))
        return infos

    def get_flow_info(self, flow_ref: str, project_dir: Path) -> FlowInfo:
        file_path = self.find_flow_file(project_dir, flow_ref)
        return self._info(file_path, self.load_flow_from_file(file_path), project_dir / "flows")

    @staticmethod
    def _flow_files(flows_dir: Path) -> list[Path]:
        """The project's flow files and the built-in ones it has no copy of."""
        own = definition_paths.files_by_id(flows_dir, (".flow",)) if flows_dir.is_dir() else {}
        builtin = {k: v for k, v in builtin_flow_files().items() if k not in own}
        return [path for _, path in sorted({**own, **builtin}.items())]

    def _info(self, file_path: Path, config: FlowConfig, flows_dir: Path) -> FlowInfo:
        flow_id = self.flow_ref_for(file_path)
        shipped = file_path.resolve().is_relative_to(BUILTIN_FLOWS_DIR.resolve())
        builtin = is_builtin_flow(flow_id)
        return FlowInfo(
            id=flow_id,
            name=config.name,
            # The path below flows/, as the file API takes it (a built-in
            # flow's: where its project copy goes)
            file_name=file_path.name if shipped else definition_paths.relative_name(flows_dir, file_path),
            file_path=str(file_path),
            config=config,
            builtin=builtin,
            overridden=builtin and not shipped,
        )

    def list_flows_in_project(self, project_dir: Path) -> list[FlowConfig]:
        """
        Scans the project's 'flows' directory for all markdown flow definitions.
        """
        flows: list[FlowConfig] = []
        for file_path in self._flow_files(project_dir / "flows"):
            try:
                flows.append(self.load_flow_from_file(file_path))
            except Exception as exc:
                logger.warning(
                    f"Skipping invalid flow file '{file_path.name}': {exc}"
                )
        return flows

def _pop_path(data: Any, path: tuple[Any, ...]) -> None:
    """Removes the value at an error location from parsed YAML, if it is there."""
    for part in path[:-1]:
        try:
            data = data[part]
        except (KeyError, IndexError, TypeError):
            return
    if isinstance(data, dict):
        data.pop(path[-1], None)


def _with_duplicates(config: FlowConfig, text: str) -> FlowConfig:
    """Notes the keys written twice in the frontmatter, for the check."""
    parts = frontmatter_parts(text) if text.startswith("---") else None
    config._duplicate_keys = duplicate_keys(parts[0] if parts else text)
    return config
