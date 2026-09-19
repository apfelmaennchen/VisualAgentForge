import inspect
import json
from collections.abc import Callable
from typing import Any
from pydantic import ValidationError

from visual_agent_forge.backend.forge.tools.run_async_sync import run_async_sync


class ToolExecutor:
    """
    Manages tool schemas and safe synchronous execution of registered tools.
    Handles both synchronous tools and asynchronous sub-agent tools transparently.
    """

    def __init__(
        self,
        tools: list[Callable] | None = None,
        context: dict[str, Any] | None = None,
    ):
        self.context: dict[str, Any] = context or {}
        self.schemas: list[dict[str, Any]] = []
        self.registry: dict[str, Callable] = {}
        self.set_tools(tools or [])

    def set_tools(self, tools: list[Callable]) -> None:
        self.schemas = []
        self.registry = {}
        if tools:
            self.register_tools(tools)

    def register_tools(self, tools: list[Callable]) -> None:
        for fn in tools:
            schema = getattr(fn, "ollama_schema", getattr(fn, "schema", None))
            if schema:
                self.schemas.append(schema)

            tool_name = getattr(
                fn, "get_name", lambda: getattr(fn, "tool_name", getattr(fn, "__name__", str(fn)))
            )()
            self.registry[tool_name] = fn

    def execute(
        self,
        tool_name: str,
        raw_args: Any,
        execution_context: dict[str, Any] | None = None,
    ) -> str:
        """
        Executes a registered tool synchronously.
        If the tool is asynchronous (like run_sub_agent), runs and waits for it seamlessly.
        """
        if tool_name not in self.registry:
            return f"Error: Tool '{tool_name}' is not registered in active tools."

        func = self.registry[tool_name]

        # 1. Normalize input arguments
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                return f"Error: Arguments for '{tool_name}' must be a valid JSON object."
        elif isinstance(raw_args, dict):
            args = raw_args.copy()
        elif raw_args is None:
            args = {}
        else:
            return f"Error: Invalid argument type passed to tool."

        # 2. Merge context
        active_context = {**self.context, **(execution_context or {})}

        # 3. Inject underscores context variables
        try:
            func_sig = inspect.signature(func)
            for param_name in func_sig.parameters:
                if param_name.startswith("_") and param_name in active_context:
                    args[param_name] = active_context[param_name]
        except Exception as sig_err:
            return f"Signature Error for tool '{tool_name}': {sig_err!s}"

        # 4. Synchronous execution with transparent Async bridge
        try:
            is_async = inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(
                getattr(func, "__wrapped__", None)
            )

            if is_async:
                # Bridge async sub-agent tools to sync execution
                result = run_async_sync(func(**args))
            else:
                result = func(**args)

            return str(result)

        except ValidationError as ve:
            return f"Validation Error for tool '{tool_name}': {ve.errors()}"
        except Exception as e:
            return f"Execution error in tool '{tool_name}': {e!s}"