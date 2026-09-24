"""The agent inspector's tool picker: grouping, filtering and the value it
writes into the agent file (no browser)."""

from visual_agent_forge.backend.forge.tools.reference import all_tool_infos
from visual_agent_forge.frontend.components.tool_picker import ALL, group, matches, normalize
from visual_agent_forge.schemas.tools import ToolCategory, ToolInfo


def info(name, category=ToolCategory.MAIL, description="", approval=None):
    return ToolInfo(name=name, summary=description, description=description, category=category,
                    category_label=category.label, approval=approval)


def test_groups_follow_the_category_order_of_the_api():
    grouped = group(all_tool_infos())
    assert list(grouped)[:3] == ["Mail", "Spreadsheets", "Documents and files"]
    assert "smtp_send_email" in [i.name for i in grouped["Mail"]]


def test_filter_matches_name_description_and_category():
    send = info("smtp_send_email", description="Sends an email with attachments.")
    assert matches(send, "mail attach") and matches(send, "SMTP") and matches(send, "")
    assert not matches(send, "pdf")


def test_value_written_to_the_agent_file():
    names = ["imap_read_emails", "smtp_send_email", "calculator"]
    assert normalize({"calculator", "imap_read_emails"}, names) == ["imap_read_emails", "calculator"]
    assert normalize({"calculator", ALL}, names) == [ALL]
    # Unknown names (a typo, a removed tool) are kept, not silently dropped
    assert normalize(["calculater", "calculator"], names) == ["calculator", "calculater"]
    assert normalize([], names) == []
