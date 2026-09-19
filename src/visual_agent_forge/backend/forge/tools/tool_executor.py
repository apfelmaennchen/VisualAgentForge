import inspect
import json
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError


class ToolExecutor:
    """
    Manages tool schemas and safe execution of registered tools.
    Automatically enriches tool invocations with hidden context parameters (_*).
    """

    def __init__(
        self,
        tools: list[Callable] | None = None,
        context: dict[str, Any] | None = None,
    ):
        self.context: dict[str, Any] = context or {}
        # Initialize self.schemas and self.registry & populate if tools are provided
        self.set_tools(tools or [])

    def set_tools(self, tools: list[Callable]) -> None:
        """Clears existing schemas/registry and registers the new list of tools."""
        self.schemas = []
        self.registry = {}
        if tools:
            self.register_tools(tools)

    def register_tools(self, tools: list[Callable]) -> None:
        """Extracts schemas and constructs the name-to-function lookup registry."""
        for fn in tools:
            schema = getattr(fn, "ollama_schema", getattr(fn, "schema", None))
            if schema:
                self.schemas.append(schema)

            if hasattr(fn, "get_name"):
                tool_name = fn.get_name()
            else:
                tool_name = getattr(
                    fn, "tool_name", getattr(fn, "__name__", str(fn))
                )

            self.registry[tool_name] = fn

    def execute(
        self,
        tool_name: str,
        raw_args: Any,
        execution_context: dict[str, Any] | None = None,
    ) -> str:
        """
        Safely executes a registered tool, normalizes input arguments,
        and injects hidden infrastructure context parameters (_*).
        """
        if tool_name not in self.registry:
            return f"Error: Tool '{tool_name}' is not registered in active tools."

        func = self.registry[tool_name]

        # 1. Normalize LLM arguments to a dictionary
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                return (
                    f"Error: Arguments for '{getattr(func, 'tool_name', tool_name)}' "
                    f"must be a valid JSON object, got: {raw_args}"
                )
        elif isinstance(raw_args, dict):
            args = raw_args.copy()  # Create a shallow copy to prevent side effects
        elif raw_args is None:
            args = {}
        else:
            return f"Error: Invalid argument type '{type(raw_args).__name__}' passed to tool."

        # 2. Merge context sources (execution_context overrides instance context_data)
        active_context = {**self.context, **(execution_context or {})}

        # 3. Inject only the underscored parameters explicitly expected by the tool's signature
        try:
            func_sig = inspect.signature(func)
            for param_name in func_sig.parameters:
                if param_name.startswith("_") and param_name in active_context:
                    args[param_name] = active_context[param_name]
        except Exception as sig_err:
            return f"Signature Error for tool '{getattr(func, 'tool_name', tool_name)}': {sig_err!s}"

        # 4. Safe execution & error handling
        try:
            result = func(**args)
            return str(result)
        except ValidationError as ve:
            return f"Validation Error for tool '{getattr(func, 'tool_name', tool_name)}': {ve.errors()}"
        except TypeError as te:
            return f"Argument Error for tool '{getattr(func, 'tool_name', tool_name)}': {te!s}"
        except Exception as e:
            return f"Execution error in tool '{getattr(func, 'tool_name', tool_name)}': {e!s}"