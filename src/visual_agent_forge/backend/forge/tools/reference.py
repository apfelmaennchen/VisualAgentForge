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
import re
from collections.abc import Callable
from typing import Any

from visual_agent_forge.backend.forge.tools import get_all_tools_map, get_tool_name

# Tool module -> area; order of the areas in the reference
AREAS: dict[str, list[str]] = {
    "Mail": ["imap_tool", "smtp_tool"],
    "Spreadsheets": ["tabular_file_tool"],
    "Documents and files": ["pdf_file_tool", "ocr_image_tool", "file_download_tool"],
    "Knowledge": ["knowledge_search", "knowledge_fetch_chunk", "knowledge_fetch_context_window"],
    "Web": ["ddgs_websearch_tool", "trafilatura_tool", "linkedin_search_tool", "generic_api_request_tool"],
    "Places": ["osm_geocode_search", "osm_route_planner"],
    "Agent helpers": ["run_sub_agent", "skill_loader_tool", "memory_tool", "calculator_tool", "datetime_tool"],
}
OTHER_AREA = "Other"

_GET_ENV = re.compile(r"get_env\(\s*[\"']([A-Z][A-Z0-9_]+)[\"']")


def _module_name(tool: Callable) -> str:
    return tool.__module__.rsplit(".", 1)[-1]


def area_of(tool: Callable) -> str:
    module = _module_name(tool)
    return next((area for area, modules in AREAS.items() if module in modules), OTHER_AREA)


def approval_rule(tool: Callable) -> str | None:
    flag = getattr(tool, "requires_approval", False)
    if callable(flag):
        return getattr(tool, "approval_note", None) or "depends on the arguments"
    return "always" if flag else None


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
    grouped: dict[str, list[Callable]] = {area: [] for area in [*AREAS, OTHER_AREA]}
    for tool in get_all_tools_map().values():
        grouped[area_of(tool)].append(tool)
    order = {module: i for i, module in enumerate(m for ms in AREAS.values() for m in ms)}
    for tools in grouped.values():
        tools.sort(key=lambda t: (order.get(_module_name(t), 999), get_tool_name(t)))
    return {area: tools for area, tools in grouped.items() if tools}


def render_tool(tool: Callable, heading: str = "###") -> str:
    name = get_tool_name(tool)
    lines = [f"{heading} `{name}`", "", tool.ollama_schema["function"]["description"], ""]
    facts = []
    rule = approval_rule(tool)
    if rule:
        facts.append(f"**Approval:** {rule}")
    used = settings_used(tool)
    if used:
        facts.append("**Settings:** " + ", ".join(f"`{s}`" for s in used))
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
            mark = " (approval)" if approval_rule(tool) else ""
            lines.append(f"  {get_tool_name(tool):<32} {tool.get_summary(70)}{mark}")
    return "\n".join(lines) + "\n"
