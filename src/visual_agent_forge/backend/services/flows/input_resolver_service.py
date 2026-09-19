"""
Visual Agent Forge - Input Resolver Service
============================================
Resolves dynamic Jinja2 inputs and references between flow steps,
initial flow inputs, and execution context.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any
from jinja2.sandbox import SandboxedEnvironment

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.flows import FlowStep


class InputResolverError(Exception):
    """Raised when input resolution or template rendering fails."""
    pass


class InputResolverService:
    """Service for evaluating step input dynamic references against previous step outputs and initial inputs."""

    def __init__(self, sandboxed_env: SandboxedEnvironment | None = None) -> None:
        self.sandboxed_env = sandboxed_env or SandboxedEnvironment()

    def resolve_step_inputs(
        self,
        step: FlowStep,
        step_results: dict[str, Any],
        initial_inputs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Resolves static and dynamic Jinja template expressions in step inputs.

        Supports:
        - Flat top-level references: {{ topic }}
        - Explicit initial input references: {{ initial_inputs.topic }} or {{ inputs.topic }}
        - Previous step outputs: {{ steps.step_search }}
        """
        initial_inputs = initial_inputs or {}
        step_results = step_results or {}

        # Build context supporting both flat variables and explicit namespaces
        context: dict[str, Any] = {
            # Explicit namespaces
            "initial_inputs": initial_inputs,
            "inputs": initial_inputs,
            "steps": step_results,
            # Unpack initial_inputs at root level for flat {{ topic }} access
            **initial_inputs,
        }

        resolved: dict[str, Any] = {}
        for key, value in step.inputs.items():
            resolved[key] = self._resolve_value(value, context)

        return resolved

    def _resolve_value(self, value: Any, context: dict[str, Any]) -> Any:
        """Recursively resolves nested data structures and Jinja2 template strings."""
        if isinstance(value, str):
            if "{{" in value or "{%" in value:
                try:
                    template = self.sandboxed_env.from_string(value)
                    return template.render(**context)
                except Exception as exc:
                    logger.error(
                        f"Failed to render input template string '{value}': {exc}",
                        exc_info=True,
                    )
                    raise InputResolverError(
                        f"Failed to render template expression '{value}': {exc}"
                    ) from exc
            return value

        if isinstance(value, dict):
            return {k: self._resolve_value(v, context) for k, v in value.items()}

        if isinstance(value, list):
            return [self._resolve_value(v, context) for v in value]

        return value