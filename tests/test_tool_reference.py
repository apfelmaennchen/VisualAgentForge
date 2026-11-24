"""docs/reference/tools.md is generated from the tools' metadata and must be current."""

import json
from pathlib import Path

from visual_agent_forge.backend.forge.tools import get_all_tools_map, get_tool_name
from visual_agent_forge.backend.forge.tools import reference
from visual_agent_forge.schemas.tools import ToolCategory

PAGE = Path(__file__).resolve().parents[1] / "docs" / "reference" / "tools.md"


def test_reference_page_is_current():
    assert PAGE.read_text(encoding="utf-8") == reference.render_markdown(), (
        "docs/reference/tools.md is out of date: run "
        "'uv run vaf tools --markdown > docs/reference/tools.md'"
    )


def test_every_parameter_is_described():
    """The model reads these descriptions too; an empty one is a bad prompt."""
    missing = [
        f"{get_tool_name(tool)}.{row['name']}"
        for tool in get_all_tools_map().values()
        for row in reference.parameters(tool)
        if not row["description"].strip()
    ]
    assert not missing, f"Parameters without a description: {missing}"


def test_conditional_approvals_are_explained():
    unexplained = [
        get_tool_name(tool) for tool in get_all_tools_map().values()
        if callable(getattr(tool, "requires_approval", False)) and not getattr(tool, "approval_note", None)
    ]
    assert not unexplained, f"Add approval_note=... to @ollama_tool of: {unexplained}"


def test_tools_kept_out_of_flows_say_why():
    tools = get_all_tools_map().values()
    silent = [get_tool_name(t) for t in tools if not getattr(t, "in_flows", True) and not getattr(t, "flow_note", None)]
    assert not silent, f"Add flow_note=... to @ollama_tool of: {silent}"
    assert {get_tool_name(t) for t in tools if not t.in_flows} == {
        "load_skill_profile", "load_skill_resource", "run_sub_agent", "list_flows", "start_flow", "get_flow_run"}


def test_every_tool_has_a_category():
    missing = [get_tool_name(t) for t in get_all_tools_map().values()
               if not isinstance(getattr(t, "category", None), ToolCategory)]
    assert not missing, f"Add category=ToolCategory.<...> to @ollama_tool of: {missing}"


def test_tool_info_for_the_ui():
    infos = {i.name: i for i in reference.all_tool_infos()}
    assert len(infos) == len(get_all_tools_map())
    send = infos["smtp_send_email"]
    assert (send.category, send.category_label, send.approval) == (ToolCategory.MAIL, "Mail", "always")
    assert "SMTP_SERVER" in send.settings
    assert {p.name for p in send.parameters} >= {"to_addresses", "subject", "body"}
    assert infos["calculator"].approval is None and infos["calculator"].category is ToolCategory.AGENT
    # Grouped in the categories' order
    order = [i.category for i in reference.all_tool_infos()]
    assert order == sorted(order, key=list(ToolCategory).index)


def test_tools_with_data_for_flows_say_what_it_holds():
    """_json_output is for flows only: never in the model's schema, and the
    reference and editor tell flow authors what the data holds."""
    import inspect

    offering = [t for t in get_all_tools_map().values() if "_json_output" in inspect.signature(t).parameters]
    assert {get_tool_name(t) for t in offering} >= {
        "analyze_tabular_file", "imap_read_emails", "imap_list_folders", "imap_download_attachments",
        "websearch", "render_typst", "search_tabular_file_rows", "knowledge_search", "geocode_search",
        "route_planner", "get_current_datetime", "download_file"}
    for tool in offering:
        assert getattr(tool, "data_note", None), get_tool_name(tool)
        assert "_json_output" not in json.dumps(tool.ollama_schema), get_tool_name(tool)


def test_every_tool_for_flows_says_what_it_gives():
    """The builder and the flow check read a step's result from data_note:
    without one, a wrong field (steps.read.text) only fails the run. Text
    results say so ("text: ..."), data their fields ("{rows: [...]}")."""
    missing = [get_tool_name(t) for t in get_all_tools_map().values()
               if getattr(t, "in_flows", True) and not getattr(t, "data_note", None)]
    assert not missing, f"Add data_note=... to @ollama_tool of: {missing}"


def test_a_summary_ends_at_a_sentence_not_in_its_middle():
    """The watch form and the builder show it: 'Lists the sub-folders and
    files of a folder of the project ('.' for the project's own folders),
    e.g. to see which fil...' told nobody anything."""
    from visual_agent_forge.backend.forge.tools.tool_decorator import summary_of

    text = "Lists the folders and files in a folder of the project. Folder '.' is the project folder itself."
    assert summary_of(text, 80) == "Lists the folders and files in a folder of the project."
    # Too little said by the first sentence: the next one too, cut at a word
    assert summary_of("Mail tool. Lists or searches emails in INBOX or another folder, newest first.", 60) == \
        "Mail tool. Lists or searches emails in INBOX or another…"
    assert summary_of("Short.", 60) == "Short."
