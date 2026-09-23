"""
Visual Agent Forge - Input Resolver Service
===========================================
Resolves input parameters and Jinja2 expressions for flow steps.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import json
from typing import Any
from jinja2.sandbox import SandboxedEnvironment

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.schemas.flows import FlowStep


class InputResolverService:
    """Resolves step inputs by evaluating Jinja2 templates against flow state."""

    def __init__(self) -> None:
        self.env = SandboxedEnvironment()

    def resolve_step_inputs(
        self,
        step: FlowStep,
        step_results: dict[str, Any],
        initial_inputs: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Resolves Jinja expressions in step inputs using current execution state.

        Jinja Context Scope:
        - steps: Dict of previous step execution results.
        - inputs: Dict of initial/iteration input parameters.
        - **initial_inputs: Unpacked iteration & flow variables (e.g. topic, loop).
        """
        if not step.inputs:
            return {}

        # Unpack initial_inputs directly into context for top-level access (topic, loop, etc.)
        context = {
            "steps": step_results,
            "inputs": initial_inputs,
            # Legacy alias used by older project templates
            "initial_inputs": initial_inputs,
            # Makes {{ topic }} and {{ loop.index }} directly available
            **initial_inputs,
        }

        resolved: dict[str, Any] = {}
        for key, raw_val in step.inputs.items():
            resolved[key] = self._resolve_value(raw_val, context)

        return resolved

    def _resolve_value(self, val: Any, context: dict[str, Any]) -> Any:
        if isinstance(val, str) and "{{" in val and "}}" in val:
            try:
                template = self.env.from_string(val)
                rendered = template.render(context).strip()

                # Try parsing rendered result if it represents a JSON/Python data structure
                if (rendered.startswith("[") and rendered.endswith("]")) or (
                    rendered.startswith("{") and rendered.endswith("}")
                ):
                    try:
                        return json.loads(rendered)
                    except Exception:
                        try:
                            return ast.literal_eval(rendered)
                        except Exception:
                            pass
                return rendered
            except Exception as err:
                logger.warning(f"Failed to render Jinja expression '{val}': {err}")
                return val
        elif isinstance(val, dict):
            return {k: self._resolve_value(v, context) for k, v in val.items()}
        elif isinstance(val, list):
            return [self._resolve_value(v, context) for v in val]

        return val