"""
Visual Agent Forge - Variable Resolver Utility
===============================================
Handles dynamic variable resolution, dotted-path dictionary traversal,
and Jinja string interpolation for flow step inputs.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Heavily human reviewed and refactored
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import json
import re
from typing import Any

from jinja2 import Environment, select_autoescape


def _safe_serialize_to_string(value: Any) -> str:
    """Ensures non-string values are serialized to JSON during Jinja rendering."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


class VariableResolver:
    """
    Utility class for resolving dynamic variables, dotted-path references,
    and Jinja template strings across step context dictionaries.
    """

    # validate strings that represent qualified names, file paths, or identifiers with extensions.
    # It ensures that the string starts with a valid "identifier" (like a variable name) and ends
    # with one or more dot-separated segments.
    PATH_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*(\.[a-zA-Z0-9_]+)+$")

    # identify simple, "pure" Jinja2 variables like {{ user.name }} within a string
    # "redundant" character escape \{\{ and \}\} used on purpose to make intent clear
    PURE_JINJA_PATTERN = re.compile(r"^\s*\{\{\s*([a-zA-Z_][a-zA-Z0-9_.]*)\s*\}\}\s*$")

    def __init__(self, jinja_env: Environment | None = None) -> None:
        self.jinja_env = jinja_env or Environment(
            finalize=_safe_serialize_to_string,
            autoescape=select_autoescape(
                enabled_extensions=("html", "xml"),
                default_for_string=False,
            ),
        )

    @staticmethod
    def resolve_path(data: dict[str, Any], path: str) -> Any:
        """Walks a dotted path through nested dicts and lists safely."""
        parts = path.split(".")
        curr: Any = data
        for part in parts:
            if isinstance(curr, dict) and part in curr:
                curr = curr[part]
            elif isinstance(curr, (list, tuple)) and part.isdigit():
                idx = int(part)
                if idx < len(curr):
                    curr = curr[idx]
                else:
                    return None
            else:
                return None

        return curr

    @staticmethod
    def build_step_context(
        initial_inputs: dict[str, Any] | None,
        step_results: dict[str, Any],
        step_job_ids: dict[str, str],
    ) -> dict[str, Any]:
        """Flattens initial inputs and step outputs into a unified context dict."""
        flat_context: dict[str, Any] = {"steps": {}}

        if isinstance(initial_inputs, dict):
            flat_context.update(initial_inputs)
            flat_context["inputs"] = initial_inputs
            flat_context["initial_inputs"] = initial_inputs

        steps_data: dict[str, Any] = {}
        for step_id, step_output in step_results.items():
            steps_data[step_id] = {
                "output": step_output,
                "result": step_output,
                "stdout": (
                    step_output
                    if isinstance(step_output, str)
                    else json.dumps(step_output, default=str)
                ),
                "job_id": step_job_ids.get(step_id),
            }
            flat_context[f"{step_id}_output"] = step_output

        flat_context["steps"] = steps_data
        return flat_context

    def resolve_inputs(
        self,
        step_inputs: dict[str, Any],
        flat_context: dict[str, Any],
    ) -> dict[str, Any]:
        """Resolves template strings and path references in step input dicts."""
        resolved_inputs: dict[str, Any] = {}

        # Ensure root 'steps' namespace is always present
        if "steps" not in flat_context or not isinstance(
            flat_context.get("steps"), dict
        ):
            flat_context["steps"] = {}

        for key, raw_val in step_inputs.items():
            if isinstance(raw_val, str):
                # 1. Pure Jinja variable expression: preserve raw Python object
                pure_var_match = self.PURE_JINJA_PATTERN.fullmatch(raw_val)
                if pure_var_match:
                    var_path = pure_var_match.group(1)
                    resolved_val = self.resolve_path(flat_context, var_path)
                    if resolved_val is not None:
                        resolved_inputs[key] = resolved_val
                        continue

                # 2. Multi-variable or embedded Jinja template string
                if "{{" in raw_val and "}}" in raw_val:
                    template = self.jinja_env.from_string(raw_val)
                    resolved_inputs[key] = template.render(**flat_context)

                # 3. Explicit dotted-path reference (e.g. "steps.fetch_code.output")
                elif self.PATH_PATTERN.match(raw_val.strip()):
                    resolved_val = self.resolve_path(
                        flat_context, raw_val.strip()
                    )
                    if resolved_val is not None:
                        resolved_inputs[key] = resolved_val
                    else:
                        resolved_inputs[key] = raw_val

                # 4. Plain string literal
                else:
                    resolved_inputs[key] = raw_val
            else:
                resolved_inputs[key] = raw_val

        return resolved_inputs