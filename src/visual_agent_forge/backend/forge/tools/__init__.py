"""Visual Agent Forge - Tools Package"""

from collections.abc import Callable
from typing import TYPE_CHECKING

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.forge.tools.tool_executor import ToolExecutor, ToolResult

# Type hints for static analyzers (PyCharm / MyPy / VS Code)
# Avoids "Unresolved reference" warnings without causing runtime circular imports
if TYPE_CHECKING:
    DEFAULT_TOOLS: list[Callable]
    ALL_TOOLS: list[Callable]
    ALL_TOOLS_MAP: dict[str, Callable]

__all__ = [
    "ALL_TOOLS",
    "ALL_TOOLS_MAP",
    "DEFAULT_TOOLS",
    "ToolExecutor",
    "ToolResult",
    "get_all_tools",
    "get_all_tools_map",
    "get_default_tools",
    "get_tool_name",
    "ollama_tool",
    "resolve_tools",
]

_REGISTRY_CACHE = None


def get_tool_name(fn: Callable) -> str:
    """Extracts the canonical name of a tool function or decorated callable."""
    if hasattr(fn, "get_name"):
        return fn.get_name()
    return getattr(fn, "tool_name", getattr(fn, "__name__", str(fn)))


def _load_tool_registry() -> tuple[list[Callable], list[Callable], dict[str, Callable]]:
    """
    Lazily imports and registers all library tools once.
    Prevents circular import chains at module startup.
    """
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is not None:
        return _REGISTRY_CACHE

    from visual_agent_forge.backend.forge.tools.library.calculator_tool import (
        calculator,
    )
    from visual_agent_forge.backend.forge.tools.library.datetime_tool import (
        get_current_datetime,
    )
    from visual_agent_forge.backend.forge.tools.library.ddgs_websearch_tool import (
        websearch,
    )
    from visual_agent_forge.backend.forge.tools.library.file_download_tool import (
        download_file,
    )
    from visual_agent_forge.backend.forge.tools.library.openalex_tool import openalex_search
    from visual_agent_forge.backend.forge.tools.library.generic_api_request_tool import (
        generic_api_request,
    )
    from visual_agent_forge.backend.forge.tools.library.imap_tool import (
        imap_create_folder,
        imap_delete_email,
        imap_download_attachments,
        imap_list_folders,
        imap_move_email,
        imap_read_emails,
        imap_set_flags,
    )
    from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_context_window import (
        knowledge_fetch_context_window,
    )
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import (
        knowledge_list_structure,
        knowledge_search,
    )
    from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_chunks import knowledge_fetch_chunks
    from visual_agent_forge.backend.forge.tools.library.knowledge_add import knowledge_add
    from visual_agent_forge.backend.forge.tools.library.knowledge_move import knowledge_move
    from visual_agent_forge.backend.forge.tools.library.knowledge_delete import knowledge_delete
    from visual_agent_forge.backend.forge.tools.library.knowledge_metadata import knowledge_metadata
    from visual_agent_forge.backend.forge.tools.library.knowledge_file_outline import (
        knowledge_file_outline,
    )
    from visual_agent_forge.backend.forge.tools.library.knowledge_list_files import knowledge_list_files
    from visual_agent_forge.backend.forge.tools.library.linkedin_search_tool import (
        xray_search_linkedin,
    )
    from visual_agent_forge.backend.forge.tools.library.memory_tool import (
        memory_delete_fact,
        memory_list_keys,
        memory_retrieve_fact,
        memory_store_fact,
    )
    from visual_agent_forge.backend.forge.tools.library.ocr_image_tool import (
        ocr_image_file,
    )
    from visual_agent_forge.backend.forge.tools.library.osm_geocode_search import (
        geocode_search,
    )
    from visual_agent_forge.backend.forge.tools.library.osm_route_planner import (
        route_planner,
    )
    from visual_agent_forge.backend.forge.tools.library.pdf_file_tool import (
        analyze_pdf_file,
    )
    from visual_agent_forge.backend.forge.tools.library.file_read_tool import (
        read_file,
    )
    from visual_agent_forge.backend.forge.tools.library.file_write_tool import (
        edit_text_file,
        write_text_file,
    )
    from visual_agent_forge.backend.forge.tools.library.flow_tools import (
        check_flow_draft,
        flow_building_blocks,
        get_flow_run,
        list_flows,
        start_flow,
    )
    from visual_agent_forge.backend.forge.tools.library.run_sub_agent import (
        run_sub_agent,
    )
    from visual_agent_forge.backend.forge.tools.library.session_history_tool import (
        session_history_read,
        session_history_search,
    )
    from visual_agent_forge.backend.forge.tools.library.skill_loader_tool import (
        load_skill_profile,
        load_skill_resource,
    )
    from visual_agent_forge.backend.forge.tools.library.smtp_tool import (
        smtp_send_email,
    )
    from visual_agent_forge.backend.forge.tools.library.tabular_file_tool import (
        add_tabular_column,
        append_tabular_rows,
        analyze_tabular_file,
        batch_update_tabular_rows,
        compare_tabular_files,
        search_tabular_file_rows,
        update_tabular_file_cell,
    )
    from visual_agent_forge.backend.forge.tools.library.trafilatura_tool import (
        scrape_website,
    )
    from visual_agent_forge.backend.forge.tools.library.text_edit_tool import (
        apply_text_edits,
        compare_texts,
        merge_texts,
        split_text,
    )
    from visual_agent_forge.backend.forge.tools.library.typst_tool import markdown_to_pdf, render_typst
    from visual_agent_forge.backend.forge.tools.library.file_manage_tool import list_files, move_file

    default_tools = [
        websearch,
        scrape_website,
        get_current_datetime,
        calculator,
        load_skill_profile,
        load_skill_resource,
        # The model sees only the last turns; these find the older ones
        session_history_search,
        session_history_read,
    ]

    all_tools = [
        websearch,
        scrape_website,
        openalex_search,
        get_current_datetime,
        calculator,
        geocode_search,
        route_planner,
        download_file,
        analyze_pdf_file,
        read_file,
        write_text_file,
        edit_text_file,
        render_typst,
        markdown_to_pdf,
        apply_text_edits,
        compare_texts,
        split_text,
        merge_texts,
        move_file,
        list_files,
        xray_search_linkedin,
        knowledge_list_structure,
        knowledge_list_files,
        knowledge_search,
        knowledge_fetch_context_window,
        knowledge_file_outline,
        knowledge_fetch_chunks,
        knowledge_add,
        knowledge_move,
        knowledge_delete,
        knowledge_metadata,
        load_skill_profile,
        load_skill_resource,
        memory_store_fact,
        memory_retrieve_fact,
        memory_list_keys,
        memory_delete_fact,
        session_history_search,
        session_history_read,
        analyze_tabular_file,
        add_tabular_column,
        append_tabular_rows,
        compare_tabular_files,
        update_tabular_file_cell,
        search_tabular_file_rows,
        batch_update_tabular_rows,
        imap_read_emails,
        imap_set_flags,
        imap_move_email,
        imap_create_folder,
        imap_delete_email,
        imap_list_folders,
        imap_download_attachments,
        generic_api_request,
        ocr_image_file,
        run_sub_agent,
        list_flows,
        start_flow,
        get_flow_run,
        check_flow_draft,
        flow_building_blocks,
        smtp_send_email,
    ]

    tools_map: dict[str, Callable] = {
        get_tool_name(fn): fn for fn in all_tools
    }

    _REGISTRY_CACHE = (default_tools, all_tools, tools_map)
    return _REGISTRY_CACHE


def get_default_tools() -> list[Callable]:
    return _load_tool_registry()[0]


def get_all_tools() -> list[Callable]:
    return _load_tool_registry()[1]


def get_all_tools_map() -> dict[str, Callable]:
    return _load_tool_registry()[2]


def _unlisted_tools() -> dict[str, Callable]:
    """Tools an agent gets only by their name, outside the library (not in
    "*", the reference, the UI or flows): the weather stand-in of `vaf bench`."""
    from visual_agent_forge.backend.forge.tools.library.bench_weather_tool import (
        bench_weather_forecast,
    )

    return {get_tool_name(bench_weather_forecast): bench_weather_forecast}


def resolve_tools(
    requested_tools: list[str] | None = None,
) -> list[Callable] | None:
    """Resolves a list of tool names from an agent spec into executable Callables."""
    if not requested_tools:
        return None

    default_tools, all_tools, tools_map = _load_tool_registry()
    unlisted = _unlisted_tools()
    named_unlisted = [unlisted[n.strip()] for n in requested_tools if n.strip() in unlisted]

    cleaned_names = [name.strip().lower() for name in requested_tools]
    if "*" in cleaned_names or "all" in cleaned_names:
        return all_tools + named_unlisted
    if "default-tools" in cleaned_names:
        return default_tools + named_unlisted

    resolved: list[Callable] = []
    for tool_name in requested_tools:
        # ".py" suffix: older agent files used the module name "run_sub_agent.py"
        clean_name = tool_name.strip().removesuffix(".py")
        tool = tools_map.get(clean_name) or unlisted.get(clean_name)
        if tool is not None and tool not in resolved:
            resolved.append(tool)

    return resolved if resolved else None


def __getattr__(name: str):
    """Dynamic runtime lookup for backward-compatible module variables."""
    if name == "DEFAULT_TOOLS":
        return get_default_tools()
    if name == "ALL_TOOLS":
        return get_all_tools()
    if name == "ALL_TOOLS_MAP":
        return get_all_tools_map()
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")