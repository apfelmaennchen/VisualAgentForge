import inspect
import json
import re
from collections.abc import Callable
from functools import wraps
from typing import Any, get_type_hints

from pydantic import BaseModel, ValidationError, create_model

from visual_agent_forge.schemas.tools import ToolCategory


def validate_args(model: type[BaseModel], kwargs: dict[str, Any]) -> tuple[BaseModel, dict[str, Any]]:
    """Validates a tool call's arguments. Some models (e.g. qwen) send an
    object or list parameter as a JSON string ('params': '{"a": 1}'): where
    such a string is rejected, it is decoded and validated again. Returns
    the validated model and the (decoded) arguments; raises the original
    error if decoding does not help."""
    try:
        return model(**kwargs), kwargs
    except ValidationError as error:
        decoded = dict(kwargs)
        for problem in error.errors():
            name = problem["loc"][0] if problem["loc"] else None
            value = decoded.get(name) if isinstance(name, str) else None
            if isinstance(value, str) and value.strip()[:1] in ("{", "["):
                try:
                    parsed = json.loads(value)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, (dict, list)):
                    decoded[name] = parsed
        if decoded == kwargs:
            raise
        try:
            return model(**decoded), decoded
        except ValidationError:
            raise error from None


_SENTENCE_END = re.compile(r"(?<!e\.g)(?<!i\.e)(?<=[.!?])\s+")


def summary_of(description: str, max_len: int) -> str:
    first_line = description.split("\n")[0].strip() if description else "No description available"
    if len(first_line) <= max_len:
        return first_line
    summary = ""
    for sentence in _SENTENCE_END.split(first_line):
        candidate = f"{summary} {sentence}".strip()
        if len(candidate) > max_len:
            break
        summary = candidate
    if len(summary) >= max_len // 3:
        return summary
    # Too little said so far ('DEFAULT tool for checking emails.'): the next
    # sentence too, cut at a word
    return first_line[: max_len - 1].rsplit(" ", 1)[0].rstrip(",;:(") + "…"


def ollama_tool(
    name: str | None = None,
    description: str | None = None,
    requires_approval: bool | Callable[[dict[str, Any]], bool] = False,
    approval_note: str | None = None,
    category: ToolCategory | None = None,
    in_flows: bool = True,
    flow_note: str | None = None,
    data_note: str | None = None,
    read_only: bool = False,
    external_content: bool = False,
    approval_after_external: bool = False,
    safe_when_fixed: tuple[str, ...] = (),
):
    """
    Decorator that converts a Python function into an Ollama-compatible tool.
    Extracts type hints, generates a Pydantic input schema, and attached metadata.

    requires_approval: True, or a function of the call's arguments (e.g.
    only for non-GET requests). Such calls wait for a person's approval
    (see ToolExecutor); agents can extend or waive this per tool.
    approval_note: for a function, when it asks, in words (for the docs).
    category: the group the tool is listed in (reference, UI); every tool
    of the library names one (tests/test_tool_reference.py).
    in_flows: False for tools that only help a model think (skills, sub
    agents): a flow's tool step refuses them.
    flow_note: why, and what a flow uses instead; with in_flows=True a
    hint the flow check shows as a warning.
    data_note: for tools with a `_json_output` parameter, what their data
    holds in a flow (the reference and the flow editor show it).
    read_only: the tool only reads (files, mail, the web, the knowledge
    base) and changes nothing: a watch trigger may call it unattended.
    Needing no approval is not enough: moving mail or writing a table
    needs none either.
    external_content: the result brings text from outside (a file, a web
    page, a mail, a search hit, another agent's answer). The model gets it
    framed as data (ToolExecutor), and from then on the run counts as
    having outside content in its context.
    approval_after_external: asks for a person's approval once outside
    content is in the context (e.g. storing a lasting fact: a planted
    instruction must not become memory unseen).
    safe_when_fixed: the arguments that decide where the call's effect
    goes (an email's recipients). Written into a flow file as plain values
    (or left out), its tool step with approve: true needs no review before
    it: the flow's author chose them, a model cannot (a mail it reads, an
    input set from outside).
    """
    def decorator(func: Callable) -> Callable:
        tool_name = name or func.__name__
        tool_desc = (description or (inspect.getdoc(func) or "")).strip()

        sig = inspect.signature(func)
        type_hints = get_type_hints(func, include_extras=True)

        fields: dict[str, Any] = {}

        # 1. Build type hints and Pydantic model for Ollama schema generation
        for param_name, param in sig.parameters.items():
            if param_name in ("self", "cls"):
                continue

            # Parameters starting with "_" are treated as internal infrastructure context
            # and are excluded from the JSON schema sent to Ollama
            if param_name.startswith("_"):
                continue

            param_type = type_hints.get(param_name, str)
            default_val = (
                ... if param.default is inspect.Parameter.empty else param.default
            )
            fields[param_name] = (param_type, default_val)

        # Dynamically create the Pydantic model for input validation
        input_model: type[BaseModel] = create_model(
            f"{tool_name.title().replace('_', '')}Input", **fields
        )

        # 2. Generate Ollama function schema (completely free of hidden _context parameters)
        json_schema = input_model.model_json_schema()
        json_schema.pop("title", None)

        ollama_schema = {
            "type": "function",
            "function": {
                "name": tool_name,
                "description": tool_desc,
                "parameters": json_schema,
            },
        }

        # 3. Main execution wrapper
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Only the LLM's arguments are validated; "_" parameters are
            # injected infrastructure context (_project, _session_id, ...)
            llm_kwargs = {k: v for k, v in kwargs.items() if not k.startswith("_")}
            unknown = sorted(set(llm_kwargs) - set(fields))
            if unknown:
                raise ValueError(
                    f"Unknown argument(s) {', '.join(unknown)} for '{tool_name}'. "
                    f"Valid: {', '.join(fields) or 'none'}."
                )
            validated, llm_kwargs = validate_args(input_model, llm_kwargs)
            # Pass the validated (converted) values: "5" -> 5, "false" -> False
            converted = {name: getattr(validated, name) for name in llm_kwargs}
            return func(*args, **{**kwargs, **converted})

        # 4. Helpers & Exports
        def get_summary(max_len: int = 60) -> str:
            """The description's first sentences that fit into max_len (a
            sentence cut in its middle says something else); one that is
            longer alone is cut at a word."""
            return summary_of(tool_desc, max_len)

        # Attach metadata and helper utilities to the wrapped function
        wrapper.ollama_schema = ollama_schema
        wrapper.args_model = input_model
        wrapper.tool_name = tool_name
        wrapper.tool_desc = tool_desc
        wrapper.description = tool_desc
        wrapper.get_name = lambda: tool_name
        wrapper.get_description = lambda: tool_desc
        wrapper.get_summary = get_summary
        wrapper.format_display = lambda max_len=60: f"{tool_name} — {get_summary(max_len=max_len)}"
        wrapper.requires_approval = requires_approval
        wrapper.approval_note = approval_note
        wrapper.category = category
        wrapper.in_flows = in_flows
        wrapper.flow_note = flow_note
        wrapper.data_note = data_note
        wrapper.read_only = read_only
        wrapper.external_content = external_content
        wrapper.approval_after_external = approval_after_external
        wrapper.safe_when_fixed = tuple(safe_when_fixed)

        return wrapper

    # Support using the decorator both with and without arguments:
    # @ollama_tool or @ollama_tool(name="custom_name")
    if callable(name):
        func = name
        name = None
        return decorator(func)
    return decorator