"""
Visual Agent Forge - Tool Reference
===================================
Renders the reference of all tools from their own metadata: the description
and parameter schema the model sees, the approval rule and the project
settings a tool reads. docs/reference/tools.md is generated from it
(`vaf tools --markdown`), and a test fails when the page is out of date, so
the docs cannot drift from the code.
"""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Callable
from typing import Any

from visual_agent_forge.backend.forge.tools import get_all_tools_map, get_tool_name
from visual_agent_forge.schemas.agents import estimate_tokens
from visual_agent_forge.schemas.tools import ToolCategory, ToolInfo, ToolParameter

# Tools without a category (e.g. added by a test); the library's all have one
OTHER_AREA = "Other"

_GET_ENV = re.compile(r"get_env\(\s*[\"']([A-Z][A-Z0-9_]+)[\"']")


def category_of(tool: Callable) -> ToolCategory | None:
    return getattr(tool, "category", None)


def area_of(tool: Callable) -> str:
    category = category_of(tool)
    return category.label if category else OTHER_AREA


def approval_rule(tool: Callable) -> str | None:
    if getattr(tool, "approval_after_external", False):
        return "when outside content is in the conversation (a file, page, mail ... read)"
    flag = getattr(tool, "requires_approval", False)
    if callable(flag):
        return getattr(tool, "approval_note", None) or "depends on the arguments"
    return "always" if flag else None


def in_flows(tool: Callable) -> bool:
    return getattr(tool, "in_flows", True)


def flow_rule(tool: Callable) -> str | None:
    """The reference's line on flows: only for tools with something to say."""
    note = getattr(tool, "flow_note", None)
    if not in_flows(tool):
        return "not in a tool step" + (f". {note}" if note else "")
    return note


def settings_used(tool: Callable) -> list[str]:
    """Project settings the tool's module reads (see .env.example)."""
    try:
        source = inspect.getsource(inspect.getmodule(tool))
    except (OSError, TypeError):
        return []
    names = sorted(set(_GET_ENV.findall(source)))
    if "api_key_env_var" in source:
        names.append("<NAME> + <NAME>_HOSTS (API keys)")
    if "validate_public_url" in source or "public_request_hooks" in source:
        names.append("ALLOW_PRIVATE_HOSTS")
    return names


def _type(schema: dict[str, Any]) -> str:
    if "anyOf" in schema:
        return " or ".join(_type(s) for s in schema["anyOf"] if s.get("type") != "null")
    kind = schema.get("type")
    if kind == "array":
        items = schema.get("items") or {}
        return f"list of {_type(items)}" if items else "list"
    return {"string": "text", "integer": "integer", "number": "number",
            "boolean": "true/false", "object": "object"}.get(kind, kind or "any")


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def parameters(tool: Callable) -> list[dict[str, Any]]:
    schema = tool.ollama_schema["function"]["parameters"]
    required = set(schema.get("required") or [])
    rows = []
    for name, spec in (schema.get("properties") or {}).items():
        rows.append({
            "name": name,
            "type": _type(spec),
            "required": name in required,
            "default": spec.get("default"),
            "description": spec.get("description", ""),
        })
    return rows


def tools_by_area() -> dict[str, list[Callable]]:
    """Tools grouped by category, in the categories' order; within one in
    the order of the registry (tools of one module stay together)."""
    grouped: dict[str, list[Callable]] = {c.label: [] for c in ToolCategory}
    grouped[OTHER_AREA] = []
    for tool in get_all_tools_map().values():
        grouped[area_of(tool)].append(tool)
    return {area: tools for area, tools in grouped.items() if tools}


def tool_info(tool: Callable) -> ToolInfo:
    """What the UI shows about a tool (the same facts as the reference)."""
    category = category_of(tool)
    return ToolInfo(
        name=get_tool_name(tool),
        summary=tool.get_summary(120),
        description=tool.ollama_schema["function"]["description"],
        category=category,
        category_label=category.label if category else OTHER_AREA,
        approval=approval_rule(tool),
        settings=settings_used(tool),
        in_flows=in_flows(tool),
        flow_note=getattr(tool, "flow_note", None),
        data_note=getattr(tool, "data_note", None),
        read_only=getattr(tool, "read_only", False),
        external_content=getattr(tool, "external_content", False),
        parameters=[ToolParameter(**row) for row in parameters(tool)],
        prompt_tokens=estimate_tokens(json.dumps(tool.ollama_schema)),
    )


def all_tool_infos() -> list[ToolInfo]:
    return [tool_info(tool) for tools in tools_by_area().values() for tool in tools]


def render_tool(tool: Callable, heading: str = "###") -> str:
    name = get_tool_name(tool)
    lines = [f"{heading} `{name}`", "", tool.ollama_schema["function"]["description"], ""]
    facts = []
    rule = approval_rule(tool)
    if rule:
        fixed = getattr(tool, "safe_when_fixed", ())
        if fixed:
            rule += (f" (in a flow with {' and '.join(f'`{n}`' for n in fixed)} written as fixed values: "
                     "no review step needed)")
        facts.append(f"**Approval:** {rule}")
    used = settings_used(tool)
    if used:
        facts.append("**Settings:** " + ", ".join(f"`{s}`" for s in used))
    flows = flow_rule(tool)
    if flows:
        facts.append(f"**Flows:** {flows}")
    if getattr(tool, "data_note", None):
        facts.append(f"**Data in flows:** {tool.data_note}")
    if getattr(tool, "read_only", False):
        facts.append("**Read-only:** usable in watch triggers")
    if getattr(tool, "external_content", False):
        facts.append("**Outside content:** the model reads the result framed as data")
    if facts:
        lines += [" · ".join(facts), ""]
    rows = parameters(tool)
    if rows:
        lines += ["| Parameter | Type | Required | Default | Description |", "|---|---|---|---|---|"]
        for row in rows:
            default = "" if row["default"] is None else f"`{row['default']}`"
            lines.append(
                f"| `{row['name']}` | {row['type']} | {'yes' if row['required'] else ''} | "
                f"{_cell(default)} | {_cell(row['description'])} |"
            )
    else:
        lines.append("No parameters.")
    return "\n".join(lines) + "\n"


def render_markdown() -> str:
    grouped = tools_by_area()
    total = sum(len(tools) for tools in grouped.values())
    out = [
        "# Tool reference",
        "",
        f"**All {total} tools with the description and parameters the model sees.** "
        "Generated from the tools' own metadata — do not edit by hand; after changing a "
        "tool run `uv run vaf tools --markdown > docs/reference/tools.md` "
        "(`tests/test_tool_reference.py` fails while this page is out of date).",
        "",
        "How agents get tools, approvals and the safety rules: [concepts/tools.md](../concepts/tools.md). "
        "Settings: [configuration](configuration.md#project-settings).",
        "",
    ]
    for area, tools in grouped.items():
        out.append(f"- **{area}:** " + ", ".join(f"[`{get_tool_name(t)}`](#{get_tool_name(t)})" for t in tools))
    out.append("")
    for area, tools in grouped.items():
        out += [f"## {area}", ""]
        out += [render_tool(tool) for tool in tools]
    return "\n".join(out).rstrip() + "\n"


def render_text(name: str | None = None) -> str:
    """Terminal listing: all tools in one line each, or one tool in full."""
    tools = get_all_tools_map()
    if name:
        if name not in tools:
            raise KeyError(name)
        return render_tool(tools[name], heading="#")
    lines = []
    for area, grouped in tools_by_area().items():
        lines.append(area)
        for tool in grouped:
            mark = (" (approval)" if approval_rule(tool) else "") + ("" if in_flows(tool) else " (not in flows)")
            lines.append(f"  {get_tool_name(tool):<32} {tool.get_summary(70)}{mark}")
    return "\n".join(lines) + "\n"
