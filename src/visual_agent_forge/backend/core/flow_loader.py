"""
Visual Agent Forge - Flow Loader
================================
Parses and manages FLOW.md specification files, including frontmatter extraction,
inline script parsing using explicit fence tags or function name inference,
and pre-execution AST syntax and contract validation.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

import ast
import logging
import re
from pathlib import Path
from typing import Dict, List, Tuple
import yaml
from yaml.error import YAMLError

from visual_agent_forge.backend.schemas.flows import FlowConfig, FlowInfo

logger = logging.getLogger(__name__)


class ScriptSyntaxError(ValueError):
    """Raised when an inline script fails AST parsing or interface validation."""


class FlowLoader:
    """Parses and manages FLOW.md specification files."""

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

    # Matches top-level Python function definitions
    FUNC_NAME_REGEX = re.compile(
        r"^\s*def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(",
        re.MULTILINE,
    )

    @classmethod
    def validate_inline_script(cls, script: str, script_code: str, file_path: Path) -> None:
        """
        Validates the Python AST of an inline script block prior to execution.

        Ensures:
        1. Code is syntactically valid Python 3.12+.
        2. Target script entrypoint function exists matching `script` (or top-level code).
        """
        try:
            tree = ast.parse(script_code, filename=f"<{file_path.name}#{script}>")
        except SyntaxError as e:
            raise ScriptSyntaxError(
                f"Syntax error in inline script '{script}' ({file_path.name}:{e.lineno}): {e.msg}"
            ) from e

        # Verify that an explicit script ID has a matching top-level function definition
        has_matching_function = any(
            isinstance(node, ast.FunctionDef) and node.name == script
            for node in tree.body
        )

        if not has_matching_function:
            # Check if there are any top-level functions defined at all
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

    @classmethod
    def parse_flow_markdown(cls, raw_text: str, file_path: Path) -> Tuple[Dict, Dict[str, str], str]:
        """
        Splits YAML frontmatter from Markdown body and extracts inline script blocks.
        Supports explicit tags (```python #script) as well as fallback extraction
        of top-level `def` function names from generic Python blocks.
        Validates all extracted scripts using AST pre-parsing.
        """
        if not raw_text.startswith("---"):
            raise ValueError(
                f"Invalid FLOW.md format in {file_path}: Missing frontmatter delimiter ('---')"
            )

        parts = raw_text.split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"Invalid FLOW.md structure in {file_path}")

        try:
            frontmatter = yaml.safe_load(parts[1]) or {}
        except YAMLError as e:
            raise ValueError(
                f"Invalid YAML frontmatter syntax in {file_path}:\n{e}"
            ) from e

        documentation = parts[2].strip()

        inline_scripts: Dict[str, str] = {}

        # 1. First Pass: Extract explicitly tagged code blocks (takes precedence)
        for match in cls.EXPLICIT_SCRIPT_REGEX.finditer(documentation):
            script = match.group(1).strip()
            script_code = match.group(2)
            inline_scripts[script] = script_code

        # 2. Second Pass: Scan generic Python blocks for `def function_name(...)`
        for match in cls.GENERIC_PYTHON_REGEX.finditer(documentation):
            script_code = match.group(1)
            for fn_match in cls.FUNC_NAME_REGEX.finditer(script_code):
                fn_name = fn_match.group(1)
                # Register under function name if not already explicitly assigned
                if fn_name not in inline_scripts:
                    inline_scripts[fn_name] = script_code

        # 3. Third Pass: AST Pre-Parsing & Validation
        for script, script_code in inline_scripts.items():
            cls.validate_inline_script(script, script_code, file_path)

        # Fallback for ID and Name based on directory or file name
        if "id" not in frontmatter:
            frontmatter["id"] = (
                file_path.parent.name if file_path.name == "FLOW.md" else file_path.stem
            )

        if "name" not in frontmatter:
            frontmatter["name"] = frontmatter["id"]

        return frontmatter, inline_scripts, documentation

    @classmethod
    def load_from_file(cls, file_path: Path) -> FlowConfig:
        """Reads a single FLOW.md file and parses YAML Frontmatter, Inline Scripts + Documentation Body."""
        raw_text = file_path.read_text(encoding="utf-8")
        frontmatter, inline_scripts, documentation = cls.parse_flow_markdown(raw_text, file_path)

        return FlowConfig(
            **frontmatter,
            inline_scripts=inline_scripts,
            documentation=documentation,
        )

    @classmethod
    def load_flow(cls, flow_id: str, project_dir: Path) -> FlowConfig:
        """Sucht eine Flow-Datei über ihre ID im Projekt und lädt sie."""
        flows_dir = project_dir / "flows"

        clean_id = flow_id[:-3] if flow_id.endswith(".md") else flow_id
        target_path = Path(clean_id)

        file_path = flows_dir / target_path.with_suffix(".md")

        if not file_path.is_file():
            file_path = flows_dir / target_path / "FLOW.md"

        if not file_path.is_file():
            file_path = flows_dir / target_path

        if not file_path.is_file():
            raise FileNotFoundError(
                f"Flow '{flow_id}' wurde im Verzeichnis '{flows_dir}' nicht gefunden."
            )

        return cls.load_from_file(file_path)

    @classmethod
    def _extract_flow_id(cls, file_path: Path, flows_dir: Path) -> str:
        """Erzeugt eine saubere, einheitliche Flow-ID aus dem relativen Pfad."""
        rel_path = file_path.relative_to(flows_dir)
        if file_path.name == "FLOW.md":
            return str(rel_path.parent).replace("\\", "/")
        return str(rel_path.with_suffix("")).replace("\\", "/")

    @classmethod
    def list_flows_in_project(cls, project_dir: Path) -> List[FlowInfo]:
        """Scans the 'flows/' folder of a project recursively for .md files."""
        flows_dir = project_dir / "flows"
        if not flows_dir.exists():
            return []

        flows = []
        for file_path in sorted(flows_dir.rglob("*.md")):
            try:
                config = cls.load_from_file(file_path)
                flow_id = cls._extract_flow_id(file_path, flows_dir)

                flows.append(
                    FlowInfo(
                        id=flow_id,
                        name=config.name,
                        file_name=file_path.name,
                        file_path=str(file_path),
                        config=config,
                    )
                )
            except Exception as e:
                logger.warning("Could not parse flow %s: %s", file_path.name, e)

        return flows

    @classmethod
    def get_flow_ids_in_project(cls, project_dir: Path) -> List[str]:
        """Returns relative IDs (without .md) for all flows."""
        flows_dir = project_dir / "flows"
        if not flows_dir.exists():
            return []

        flow_ids = [
            cls._extract_flow_id(fp, flows_dir)
            for fp in sorted(flows_dir.rglob("*.md"))
        ]
        return sorted(list(set(flow_ids)))