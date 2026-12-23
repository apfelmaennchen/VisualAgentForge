"""
Visual Agent Forge - Calculator Tool
====================================
Evaluates arithmetic expressions safely: the expression is parsed into a
Python AST and only numbers, arithmetic operators and a small set of math
functions are evaluated (no eval, no names, no attributes). Huge numbers
(e.g. 9**9**9) are refused instead of blocking the worker.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

# A list of 25 positions' values is about 700 characters
MAX_EXPRESSION_CHARS = 2000
MAX_INT_BITS = 4096  # about 1233 decimal digits
MAX_EXPONENT = 10_000

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

FUNCTIONS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": lambda *values: sum(values[0]) if len(values) == 1 and isinstance(values[0], list) else sum(values),
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "ceil": math.ceil,
    "floor": math.floor,
}

CONSTANTS = {"pi": math.pi, "e": math.e}


def _check_size(value: Any) -> Any:
    if isinstance(value, int) and value.bit_length() > MAX_INT_BITS:
        raise ValueError("The result is too large.")
    return value


def _evaluate(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and isinstance(right, (int, float)) and abs(right) > MAX_EXPONENT and abs(left) > 1:
            raise ValueError(f"Exponent {right} is too large.")
        return _check_size(OPERATORS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.operand))
    if isinstance(node, ast.Name):
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise ValueError(f"Unknown name '{node.id}'.")
    if isinstance(node, ast.Tuple):
        raise ValueError("Use '.' for decimals (16.5, not 16,5); commas only separate function arguments.")
    if isinstance(node, ast.List):
        return [_evaluate(item) for item in node.elts]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS:
        args = [_evaluate(arg) for arg in node.args]
        kwargs = {kw.arg: _evaluate(kw.value) for kw in node.keywords if kw.arg}
        return _check_size(FUNCTIONS[node.func.id](*args, **kwargs))
    if isinstance(node, ast.Call):
        name = getattr(node.func, "id", "?")
        raise ValueError(f"Unknown function '{name}'. Available: {', '.join(FUNCTIONS)}.")
    raise ValueError(f"Not allowed in an expression: {type(node).__name__}.")


def _tuple_message(text: str, count: int) -> str:
    """A comma outside a function call: a decimal comma ('16,5') or several
    calculations at once ('21.2 - 14.2, 24.2 - 15.2'). Telling a model it
    wrote a decimal comma when it did not sent it looking for the wrong
    mistake (seen with inkling-2-mini, 2026-11-26)."""
    if re.search(r"\d,\d", text):
        return "Use '.' for decimals (16.5, not 16,5); commas only separate function arguments."
    return (f"'{text}' are {count} expressions: put them in square brackets, [a, b], for a list of "
            "results, or combine them in one, e.g. max(a, b).")


def evaluate(expression: str) -> int | float | list[int | float]:
    text = str(expression or "").strip()
    if not text:
        raise ValueError("The expression is empty.")
    if len(text) > MAX_EXPRESSION_CHARS:
        raise ValueError(f"The expression is longer than {MAX_EXPRESSION_CHARS} characters.")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        raise ValueError(
            f"'{text}' is not a valid expression. Use '.' for decimals and no units or text."
        ) from None
    if isinstance(tree.body, ast.Tuple):
        raise ValueError(_tuple_message(text, len(tree.body.elts)))
    result = _evaluate(tree.body)
    # A list gives a list of results, in order: 23 positions' values were 23
    # calls of calculator, each result a message in the context (mistral-5-nano,
    # a portfolio, 2026-12-21)
    for value in result if isinstance(result, list) else [result]:
        if isinstance(value, list):
            raise ValueError("A list of lists: give one list of expressions, [a, b, c].")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("The expression does not produce a number.")
    if isinstance(result, list) and not result:
        raise ValueError("The list is empty.")
    return result


def format_number(value: int | float) -> str:
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return str(value)
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{value:.12g}"
    return str(value)


@ollama_tool(
    category=ToolCategory.AGENT,
    name="calculator",
    data_note="text: 'Result: <number>', for a list of expressions 'Results: <number>, <number>, …' in its order",
    description=(
        "Evaluates a math expression exactly. Use it for every calculation instead of "
        "mental arithmetic (percentages, sums, unit conversions, multi-step math).\n"
        "Rules: one Python-style expression; '.' for decimals (16.5, not 16,5); operators "
        "+ - * / // % and ** for powers; no units, text or assignments.\n"
        "Functions: round(x, digits), sqrt, abs, min, max, sum, log, log10, exp, sin, cos, "
        "tan, ceil, floor; constants pi, e.\n"
        "Several results in one call: a list in square brackets, e.g. '[40 * 467.3, 20 * 60.0]' "
        "gives 'Results: 18692, 1200' in the list's order.\n"
        "Examples: '75.4 * 0.70', '220 * (16.5 * 1.40) / 100', 'round(77.3 * 0.85 - 12.1, 2)'"
    ),
    read_only=True,
)
def calculator(
    expression: Annotated[str, Field(description="The expression, e.g. 'round(19.99 * 1.19, 2)'")],
) -> str:
    try:
        result = evaluate(expression)
        if isinstance(result, list):
            return f"Results: {', '.join(format_number(value) for value in result)}"
        return f"Result: {format_number(result)}"
    except ZeroDivisionError:
        raise ValueError("Division by zero.") from None
    except (OverflowError, TypeError) as exc:
        raise ValueError(f"Cannot calculate '{expression}': {exc}") from None
