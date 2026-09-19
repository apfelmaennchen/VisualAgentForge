from typing import List, Callable, Dict, Optional

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.forge.tools.tool_executor import ToolExecutor

# TOOL LIBRARY
from visual_agent_forge.backend.forge.tools.library.trafilatura_tool import scrape_website
from visual_agent_forge.backend.forge.tools.library.datetime_tool import get_current_datetime
from visual_agent_forge.backend.forge.tools.library.ddgs_websearch_tool import websearch
from visual_agent_forge.backend.forge.tools.library.calculator_tool import calculator
from visual_agent_forge.backend.forge.tools.library.osm_geocode_search import geocode_search
from visual_agent_forge.backend.forge.tools.library.osm_route_planner import route_planner
from visual_agent_forge.backend.forge.tools.library.tabular_file_tool import analyze_tabular_file, compare_tabular_files, update_tabular_file_cell, search_tabular_file_rows
from visual_agent_forge.backend.forge.tools.library.file_download_tool import download_file
from visual_agent_forge.backend.forge.tools.library.pdf_file_tool import analyze_pdf_file
from visual_agent_forge.backend.forge.tools.library.linkedin_search_tool import xray_search_linkedin
from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_chunk import knowledge_fetch_chunk
from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_context_window import knowledge_fetch_context_window
from visual_agent_forge.backend.forge.tools.library.knowledge_search import knowledge_search, knowledge_list_structure
from visual_agent_forge.backend.forge.tools.library.skill_loader_tool import load_skill_profile
from visual_agent_forge.backend.forge.tools.library.memory_tool import memory_store_fact, memory_retrieve_fact, memory_list_keys
from visual_agent_forge.backend.forge.tools.library.imap_tool import imap_create_folder, imap_move_email, imap_read_emails, imap_set_flags
from visual_agent_forge.backend.forge.tools.library.imap_tool import imap_delete_email, imap_list_folders, imap_download_attachments
from visual_agent_forge.backend.forge.tools.library.generic_api_request_tool import generic_api_request
from visual_agent_forge.backend.forge.tools.library.ocr_image_tool import ocr_image_file

# PREDEFINED TOOL SETS
DEFAULT_TOOLS = [
    websearch,
    scrape_website,
    get_current_datetime,
    calculator,
    load_skill_profile,
]

ALL_TOOLS = [
    websearch,
    scrape_website,
    get_current_datetime,
    calculator,
    geocode_search,
    route_planner,
    download_file,
    analyze_pdf_file,
    xray_search_linkedin,
    knowledge_list_structure,
    knowledge_search,
    knowledge_fetch_chunk,
    knowledge_fetch_context_window,
    load_skill_profile,
    memory_store_fact,
    memory_retrieve_fact,
    memory_list_keys,
    analyze_tabular_file,
    compare_tabular_files,
    update_tabular_file_cell,
    search_tabular_file_rows,
    imap_read_emails,
    imap_set_flags,
    imap_move_email,
    imap_create_folder,
    imap_delete_email,
    imap_list_folders,
    imap_download_attachments,
    generic_api_request,
    ocr_image_file,
]

def get_tool_name(fn: Callable) -> str:
    """
    Extracts the canonical name of a tool function or decorated callable.
    """
    if hasattr(fn, "get_name"):
        return fn.get_name()
    return getattr(fn, "tool_name", getattr(fn, "__name__", str(fn)))


ALL_TOOLS_MAP: Dict[str, Callable] = {
    get_tool_name(fn): fn for fn in ALL_TOOLS
}


def resolve_tools(requested_tools: Optional[List[str]] = None) -> Optional[List[Callable]]:
    """
    Resolves a list of tool names (strings) from an agent specification into executable Callables.

    :param requested_tools: List of tool names as defined in AGENT.md (e.g. ["websearch", "calculator"]).
    :return: List of executable Callable tools, or None if no tools are assigned/found.
    """
    if not requested_tools:
        return None

    # Handle wildcards to grant full tool access
    cleaned_names = [name.strip().lower() for name in requested_tools]
    if "*" in cleaned_names or "all" in cleaned_names:
        return ALL_TOOLS
    if "default-tools" in cleaned_names:
        return DEFAULT_TOOLS

    resolved: List[Callable] = []

    for tool_name in requested_tools:
        clean_name = tool_name.strip()
        if clean_name in ALL_TOOLS_MAP:
            resolved.append(ALL_TOOLS_MAP[clean_name])

    return resolved if resolved else None