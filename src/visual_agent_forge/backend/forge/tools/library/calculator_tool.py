import ast
import math
import operator
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

# (Die Definitionen für SAFE_OPERATORS und SAFE_FUNCTIONS bleiben wie gehabt)
SAFE_OPERATORS = {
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

SAFE_FUNCTIONS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "ceil": math.ceil,
    "floor": math.floor,
    "pi": math.pi,
    "e": math.e,
}

def _eval_node(node):
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"Nicht-numerischer Wert: {node.value}")
    elif isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type in SAFE_OPERATORS:
            return SAFE_OPERATORS[op_type](_eval_node(node.left), _eval_node(node.right))
        raise ValueError(f"Nicht erlaubter Operator: {op_type.__name__}")
    elif isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type in SAFE_OPERATORS:
            return SAFE_OPERATORS[op_type](_eval_node(node.operand))
        raise ValueError(f"Nicht erlaubter unärer Operator: {op_type.__name__}")
    elif isinstance(node, ast.Name):
        if node.id in SAFE_FUNCTIONS:
            return SAFE_FUNCTIONS[node.id]
        raise ValueError(f"Unbekannte Konstante/Variable: {node.id}")
    elif isinstance(node, ast.Call):
        func = _eval_node(node.func)
        args = [_eval_node(arg) for arg in node.args]
        if callable(func):
            return func(*args)
        raise ValueError("Nicht aufrufbare Funktion.")
    else:
        raise ValueError(f"Nicht unterstützter Ausdruckstyp: {type(node).__name__}")


@ollama_tool(
    name="calculator",
    description=(
        "Safely evaluate mathematical expressions and perform precise numeric calculations. "
        "Use this tool whenever you need to compute values, percentages, consumption, ranges, estimates, "
        "or multi-step math problems. ALWAYS use this tool instead of mental arithmetic.\n\n"
        "SYNTAX RULES FOR 'expression':\n"
        "- Must be a single, valid Python mathematical string expression.\n"
        "- Use '.' for decimals (e.g., '16.5', NOT '16,5').\n"
        "- Use standard operators: '+', '-', '*', '/', and '**' for powers (e.g., '2**3').\n"
        "- Do NOT include units, text, or variable assignments (e.g., pass '75.4 * 0.70', NOT '75.4 kWh * 70%').\n"
        "- Supported functions: round(val, digits), sqrt(val), abs(val), min(), max().\n\n"
        "EXAMPLES:\n"
        "- Valid: '75.4 * 0.70'\n"
        "- Valid: '220 * (16.5 * 1.40) / 100'\n"
        "- Valid: 'round(77.3 * 0.85 - (220 * 21.0 * 1.40 / 100), 2)'"
    )
)
def calculator(
    expression: Annotated[
        str, 
        Field(description="The strict Python math expression string obeying the tool description rules.")
    ]
) -> str:
    try:
        clean_expr = expression.strip()
        parsed_ast = ast.parse(clean_expr, mode='eval')
        result = _eval_node(parsed_ast.body)
        
        if isinstance(result, float):
            result = round(result, 4)
            
        return f"Calculation Result: {result}"

    except ZeroDivisionError:
        return "Math Error: Division by zero is not allowed."
    except Exception as e:
        return f"Calculation failed: {str(e)}. Ensure you follow the python syntax rules (e.g., use '.' for decimals, no text/units)."