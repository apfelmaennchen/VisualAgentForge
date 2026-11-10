"""
Visual Agent Forge - Input Resolver Service
===========================================
Resolves input parameters and Jinja2 expressions for flow steps.

- A value that is exactly one expression (``"{{ steps.x }}"``) resolves to
  the native object (dict, list, number, ...), without a text round-trip.
- Any other template is rendered to text.
- Undefined variables and attributes raise (StrictUndefined), so a typo
  fails the step visibly instead of passing the raw template on.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from visual_agent_forge.schemas.flows import FlowStep

# "{{ expr }}" and nothing else (no second block inside)
_PURE_EXPRESSION = re.compile(r"^\s*\{\{(?P<expr>(?:(?!\{\{|\}\}).)*)\}\}\s*$", re.DOTALL)


class _FlowEnvironment(SandboxedEnvironment):
    """For dicts, `x.name` means the key, also when it collides with a dict
    method: a structured output field called 'items', 'keys' or 'values'
    must not resolve to the method."""

    def getattr(self, obj: Any, attribute: str) -> Any:
        if isinstance(obj, dict) and attribute in obj:
            return obj[attribute]
        return super().getattr(obj, attribute)


class TemplateResolveError(ValueError):
    """A template or expression could not be evaluated."""


class InputResolverService:
    """Resolves step inputs by evaluating Jinja2 templates against flow state."""

    def __init__(self) -> None:
        self.env = _FlowEnvironment(undefined=StrictUndefined)

    @staticmethod
    def build_context(
        step_results: dict[str, Any], initial_inputs: dict[str, Any]
    ) -> dict[str, Any]:
        """Jinja context of a scope.

        - steps: results of earlier steps in this scope
        - inputs: flow/iteration variables (legacy alias: initial_inputs)
        - the variables themselves, so {{ topic }} and {{ loop.index }} work
        """
        return {
            "steps": step_results,
            "inputs": initial_inputs,
            "initial_inputs": initial_inputs,
            **initial_inputs,
        }

    def resolve_step_inputs(
        self,
        step: FlowStep,
        step_results: dict[str, Any],
        initial_inputs: dict[str, Any],
    ) -> dict[str, Any]:
        """Resolves Jinja expressions in the step's inputs."""
        if not step.inputs:
            return {}
        context = self.build_context(step_results, initial_inputs)
        return {
            key: self.resolve_value(raw_val, context, f"inputs.{key}")
            for key, raw_val in step.inputs.items()
        }

    def resolve_value(self, val: Any, context: dict[str, Any], label: str = "value") -> Any:
        """Resolves templates in a value (recursively for dicts and lists)."""
        if isinstance(val, dict):
            return {k: self.resolve_value(v, context, f"{label}.{k}") for k, v in val.items()}
        if isinstance(val, list):
            return [self.resolve_value(v, context, label) for v in val]
        if not (isinstance(val, str) and "{{" in val and "}}" in val):
            return val

        match = _PURE_EXPRESSION.match(val)
        if match:
            result = self.evaluate(match.group("expr"), context, label)
            # Agent results are often JSON text; keep passing them on as data.
            # Not after '| string': the author asked for text
            if isinstance(result, str) and not _AS_TEXT.search(match.group("expr")):
                return _parse_structured(result.strip())
            return result

        try:
            rendered = self.env.from_string(val).render(context).strip()
        except Exception as err:
            raise TemplateResolveError(f"{label}: cannot render '{val}': {err}{_loop_hint(str(val))}") from err
        return _parse_structured(rendered)

    def render_text(self, template: str, context: dict[str, Any], label: str = "text") -> str:
        """Renders a template to text (e.g. a HITL message)."""
        try:
            return self.env.from_string(template).render(context)
        except Exception as err:
            raise TemplateResolveError(f"{label}: cannot render '{template}': {err}{_loop_hint(str(template))}") from err

    def evaluate(self, expression: str, context: dict[str, Any], label: str = "expression") -> Any:
        """Evaluates one expression (with or without {{ }}) to a native value."""
        match = _PURE_EXPRESSION.match(expression)
        source = (match.group("expr") if match else expression).strip()
        try:
            result = self.env.compile_expression(source, undefined_to_none=False)(context)
            # StrictUndefined only raises when used; a bare undefined name
            # would otherwise come back as an Undefined object.
            if isinstance(result, StrictUndefined):
                str(result)
            return result
        except Exception as err:
            raise TemplateResolveError(f"{label}: cannot evaluate '{source}': {err}{_loop_hint(source)}") from err


# An expression that ends in an explicit text conversion
_AS_TEXT = re.compile(r"\|\s*string\s*$")


def _parse_structured(rendered: str) -> Any:
    """Mixed templates render to text; text that is a list/dict literal is
    parsed back (compatibility with flows written before native values)."""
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


def _loop_hint(source: str) -> str:
    """For `loop.item` and the like (other flow tools have them): what VAF
    names the item, so a model correcting the flow knows what to write."""
    if not re.search(r"(?<![\w.])loop\.(item|value|element|current|data|row|entry)\b", source):
        return ""
    return (". In VAF the current item of a loop is the name its item_var gives (item_var: query -> "
            "'{{ query }}'); 'loop' only counts: loop.index, loop.index0, loop.total, loop.is_first, loop.is_last")
