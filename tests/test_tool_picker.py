"""The agent inspector's tool and skill pickers: grouping, filtering, the
skills API behind the skill picker and the value written into the agent
file (no browser)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import skills as skills_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.tools.reference import all_tool_infos
from visual_agent_forge.frontend.components.choice_picker import ALL, first_sentence, group, matches, normalize
from visual_agent_forge.frontend.components.skill_picker import BUILTIN, PROJECT, SkillPicker
from visual_agent_forge.frontend.components.tool_picker import ToolPicker, tool_item
from visual_agent_forge.schemas.skills import PREVIEW_CHARS, SkillSummary, SkillSummaryListResponse
from visual_agent_forge.schemas.tools import ToolCategory, ToolInfo


def info(name, category=ToolCategory.MAIL, description="", approval=None):
    return ToolInfo(name=name, summary=description, description=description, category=category,
                    category_label=category.label, approval=approval)


def test_groups_follow_the_category_order_of_the_api():
    grouped = group(ToolPicker(all_tool_infos()).items)
    assert list(grouped)[:3] == ["Mail", "Spreadsheets", "Documents and files"]
    assert "smtp_send_email" in [i.name for i in grouped["Mail"]]


def test_filter_matches_name_description_and_category():
    send = tool_item(info("smtp_send_email", description="Sends an email with attachments."))
    assert matches(send, "mail attach") and matches(send, "SMTP") and matches(send, "")
    assert not matches(send, "pdf")
    assert [b.text for b in tool_item(info("x", approval="always")).badges] == ["approval"]


def test_value_written_to_the_agent_file():
    names = ["imap_read_emails", "smtp_send_email", "calculator"]
    assert normalize({"calculator", "imap_read_emails"}, names) == ["imap_read_emails", "calculator"]
    assert normalize({"calculator", ALL}, names) == [ALL]
    # Unknown names (a typo, a removed tool) are kept, not silently dropped
    assert normalize(["calculater", "calculator"], names) == ["calculator", "calculater"]
    assert normalize([], names) == []


def test_first_sentence():
    assert first_sentence("Writes reports. Uses the template.") == "Writes reports."
    assert first_sentence("  One   line  ") == "One line"
    assert len(first_sentence("x" * 300)) == 140


def test_skill_picker_groups_project_skills_first_and_filters_by_tag():
    picker = SkillPicker([
        SkillSummary(name="vaf_help", file_path="vaf_help/SKILL.md", builtin=True, description="Answers questions about VAF."),
        SkillSummary(name="weekly_report", file_path="weekly_report/SKILL.md", tags=["reporting"],
                     tools=["tabular_read", "smtp_send_email"], description="Writes the weekly client report. Long text."),
    ])
    assert picker.names == ["weekly_report", "vaf_help"]
    assert list(group(picker.items)) == [PROJECT, BUILTIN]
    report = picker.items[0]
    assert report.summary == "Writes the weekly client report."
    assert [b.text for b in report.badges] == ["reporting", "2 tools"]
    assert matches(report, "reporting") and matches(report, "smtp") and not matches(report, "vaf")


def test_skills_api_lists_project_and_builtin_skills(tmp_path):
    project = make_project(tmp_path)
    folder = project.skills_dir / "weekly_report"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        "---\nname: weekly_report\ndescription: Writes the weekly report.\ntags: [reporting]\n"
        "tools: [tabular_read]\nversion: 1.2.0\n---\n" + "Step. " * 300, encoding="utf-8"
    )
    app = FastAPI()
    app.include_router(skills_endpoint.router, prefix="/skills")
    app.dependency_overrides[get_current_project] = lambda: project
    skills = SkillSummaryListResponse.model_validate(TestClient(app).get("/skills").json()).skills
    by_name = {s.name: s for s in skills}
    report = by_name["weekly_report"]
    assert (report.tags, report.tools, report.version, report.builtin) == (["reporting"], ["tabular_read"], "1.2.0", False)
    assert report.preview.endswith(" …") and len(report.preview) <= PREVIEW_CHARS + 2
    assert by_name["vaf_help"].builtin
