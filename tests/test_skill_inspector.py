"""Skill inspector and Skills view logic: finding a SKILL.md in a chat
answer, the text of a new skill, and the skill file API (no browser)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import skills as skills_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument
from visual_agent_forge.frontend.components.skill_inspector import extract_skill_md, new_skill_text, skill_name_of
from visual_agent_forge.frontend.components.skills_ui import session_for

SKILL = "---\nname: weekly_report\ndescription: Writes the weekly report.\n---\n# Weekly report\n\n1. Read the sheet.\n"


def test_bare_skill_md():
    assert extract_skill_md(SKILL) == SKILL


def test_fenced_skill_with_text_around_it():
    answer = f"Here is the skill:\n\n```markdown\n{SKILL}```\n\nI added a step for the sheet."
    assert extract_skill_md(answer) == SKILL


def test_fenced_skill_that_contains_code_blocks():
    body = SKILL + "\n```yaml\nkey: value\n```\n\nDone.\n"
    for outer in ("````", "```"):
        answer = f"Improved version:\n{outer}markdown\n{body}{outer}\nChanged the example."
        extracted = extract_skill_md(answer)
        assert extracted.endswith("Done.\n") and "key: value" in extracted, outer


def test_no_skill_without_name_and_description():
    assert extract_skill_md("Just an answer.") is None
    assert extract_skill_md("---\ntitle: x\n---\ntext") is None
    assert extract_skill_md("---\nname: x\n---\nno description") is None
    assert extract_skill_md("a table\n\n---\n\nand a rule") is None


def test_name_and_new_skill_text():
    assert skill_name_of(SKILL) == "weekly_report"
    text = new_skill_text("Weekly Report")
    doc = FrontmatterDocument(text)
    assert doc.get(["name"]) == "weekly_report" and doc.get(["tools"]) == []
    assert "# Weekly Report" in doc.body


def test_sessions_per_skill():
    assert session_for("Weekly Report") == "skill-weekly_report"
    assert session_for(None) == "skill-new"


def test_builder_template_uses_existing_skills_and_tools():
    from visual_agent_forge.backend.forge.tools import get_all_tools_map
    from visual_agent_forge.frontend.components.builder import BUILDER

    assert BUILDER == "vaf_builder"
    from visual_agent_forge.backend.core.agent_loader import BUILTIN_AGENTS_DIR

    doc = FrontmatterDocument((BUILTIN_AGENTS_DIR / f"{BUILDER}.md").read_text(encoding="utf-8"))
    assert doc.get(["model"]) == "default-builder" and doc.get(["preload_skills"]) is True
    assert {"agent_authoring", "task_authoring", "skill_authoring"} <= set(doc.get(["skills"]))
    tools = get_all_tools_map()
    assert all(t in tools for t in doc.get(["tools"]))
    available = skill_loader.get_available_skills(settings.TEMPLATES_DIR / "skills")
    assert set(doc.get(["skills"])) <= set(available)


def test_skill_file_api(tmp_path):
    project = make_project(tmp_path)
    (project.skills_dir / "tabular_file_operations").mkdir(parents=True)
    (project.skills_dir / "tabular_file_operations" / "SKILL.md").write_text(
        "---\nname: tabular_file_operations\ndescription: Tables.\n---\nSteps.\n", encoding="utf-8"
    )
    app = FastAPI()
    app.include_router(skills_endpoint.router, prefix="/skills")
    app.dependency_overrides[get_current_project] = lambda: project
    client = TestClient(app)

    own = client.get("/skills/tabular_file_operations/file").json()
    assert own["file_path"] == "tabular_file_operations/SKILL.md" and not own["builtin"]
    assert own["content"].startswith("---\nname: tabular_file_operations")
    builtin = client.get("/skills/skill_authoring/file").json()
    assert builtin["builtin"] and "Output format for the Skills view" in builtin["content"]
    # A new skill "tabular" is not the existing "tabular_file_operations"
    assert client.get("/skills/tabular/file").status_code == 404


def test_unknown_tools_are_named():
    from visual_agent_forge.frontend.components.skill_inspector import unknown_tools

    assert unknown_tools(["knowledge_search", "tabular_read", "*"], ["knowledge_search"]) == ["tabular_read"]


def test_skill_authoring_examples_name_real_tools():
    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR
    from visual_agent_forge.backend.forge.tools import get_all_tools_map

    text = (BUILTIN_SKILLS_DIR / "skill_authoring" / "SKILL.md").read_text(encoding="utf-8")
    assert all(t in get_all_tools_map() for t in ("analyze_tabular_file", "knowledge_search")) and "analyze_tabular_file" in text


def test_prompt_with_the_skill_for_a_review():
    from visual_agent_forge.frontend.components.skill_inspector import with_skill

    prompt = with_skill("Please review it.", "weekly_report", SKILL)
    assert prompt.startswith("Please review it.\n\nThe current SKILL.md of 'weekly_report':")
    # Four backticks: the skill's own code blocks do not end the block
    assert f"````markdown\n{SKILL.rstrip()}\n````" in prompt
    assert extract_skill_md(prompt) == SKILL


def test_task_files_in_answers_are_told_apart_from_skills():
    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR
    from visual_agent_forge.frontend.components.definition_text import extract_definition

    task = "---\nname: Mail summary\ninput_variables: [mail_text]\noutput_format: json\n---\nSummarize {{ mail_text }}.\n"
    assert extract_definition(f"Here:\n````markdown\n{task}````\nDone.") == ("task", task)
    assert extract_definition(SKILL) == ("skill", SKILL)
    assert extract_skill_md(f"```\n{task}```") is None
    # The example in task_authoring is itself recognized as a task file
    authoring = (BUILTIN_SKILLS_DIR / "task_authoring" / "SKILL.md").read_text(encoding="utf-8")
    example = authoring.split("```yaml\n", 1)[1].split("```", 1)[0]
    kind, text = extract_definition(example + "The prompt.\n")
    assert kind == "task" and "urgency" in text


def test_agent_files_in_answers():
    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR
    from visual_agent_forge.backend.forge.tools import get_all_tools_map
    from visual_agent_forge.frontend.components.definition_text import extract_definition
    from visual_agent_forge.frontend.components.agents_ui import session_for

    agent = '---\nname: "mail_assistant"\nmodel: "default"\ntools: ["imap_read_emails"]\n---\nYou sort mails.\n'
    assert extract_definition(f"````markdown\n{agent}````") == ("agent", agent)
    # A skill that names its tools stays a skill: agents name a model
    skill = "---\nname: s\ndescription: d\ntools: [x]\n---\nSteps.\n"
    assert extract_definition(skill)[0] == "skill"
    assert session_for("Mail Assistant") == "agent-mail_assistant"
    # The example in agent_authoring is an agent file with real tools
    authoring = (BUILTIN_SKILLS_DIR / "agent_authoring" / "SKILL.md").read_text(encoding="utf-8")
    example = authoring.split("```yaml\n", 1)[1].split("```", 1)[0]
    kind, text = extract_definition(example + "Prompt.\n")
    import yaml
    tools = yaml.safe_load(text.split("---")[1])["tools"]
    assert kind == "agent" and all(t in get_all_tools_map() for t in tools)


def test_shipped_agents_and_skills_name_only_existing_tools():
    import yaml

    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR
    from visual_agent_forge.backend.forge.tools import get_all_tools_map
    from visual_agent_forge.config import settings

    tools = set(get_all_tools_map())
    files = [*(settings.TEMPLATES_DIR / "agents").rglob("*.md"), *(settings.TEMPLATES_DIR / "skills").rglob("SKILL.md"),
             *BUILTIN_SKILLS_DIR.rglob("SKILL.md")]
    for path in files:
        frontmatter = yaml.safe_load(path.read_text(encoding="utf-8").split("---")[1]) or {}
        unknown = [t for t in frontmatter.get("tools") or [] if t != "*" and t not in tools]
        assert not unknown, f"{path.name}: {unknown}"


def test_mode_bar_chat_agent_follows_the_mode():
    from visual_agent_forge.frontend.components.builder import BUILDER, ModeBar

    tasks = ModeBar(None)
    assert (tasks.mode, tasks.chat_agent) == ("run", "vaf_default")
    tasks.mode = "edit"
    assert tasks.chat_agent == BUILDER and tasks.state() == {"mode": "edit", "agent": "vaf_default", "builder": BUILDER}

    skills = ModeBar(None, default_mode="edit", state={"builder": "my_builder"})
    assert skills.editing and skills.chat_agent == "my_builder"
    agents = ModeBar(None, run_selectable=False, state={"mode": "run"})
    assert agents.chat_agent is None  # the view talks to the edited agent itself
    assert ModeBar(None, state={"mode": "bogus"}).mode == "run"


def test_include_box_sends_the_file_once_and_only_when_shown():
    import asyncio

    from visual_agent_forge.frontend.components.definition_files import IncludeBox, definition_text

    class Box:
        def __init__(self, value, visible=True):
            self.value, self.visible = value, visible

        def set_value(self, value):
            self.value = value

    class Files:
        async def definition_paths(self, kind):
            return {}, None  # nothing in sub-folders: name.md

        async def download_as_text(self, kind, filename):
            return (f"saved {kind}/{filename}", None) if filename == "mail.md" else (None, "404")

    class Api:
        files = Files()

    async def load():
        return "The current tasks/mail.md", await definition_text(Api(), "tasks", "mail", lambda n: None)

    include = IncludeBox("Include task file", "task file", load)
    include.box = Box(True)
    prompt = asyncio.run(include.prepare("Review it."))
    assert prompt == "Review it.\n\nThe current tasks/mail.md:\n\n````markdown\nsaved tasks/mail.md\n````\n"
    assert include.box.value is False  # unticked: the history keeps it
    assert asyncio.run(include.prepare("Again.")) == "Again."
    # Hidden in Run mode: the agent under test never gets its own file
    include.box = Box(True, visible=False)
    assert asyncio.run(include.prepare("Hi.")) == "Hi."
    # The inspector's text (unsaved edits) wins over the saved file
    assert asyncio.run(definition_text(Api(), "tasks", "mail", lambda n: "edited")) == "edited"
    assert asyncio.run(definition_text(Api(), "tasks", "other", None)) is None


FLOW = """---
name: Weekly report
inputs:
  - name: topic
steps:
  - id: total
    type: script
    script: total
    execution_mode: python
    inputs:
      items: "{{ inputs.topic }}"
---
# Weekly report

```python
def total(items):
    return len(items)
```
"""
TASK = "---\nname: Report text\ninput_variables: [data]\noutput_format: text\n---\nWrite about {{ data }}.\n"


def test_flow_files_and_several_files_in_one_answer():
    from visual_agent_forge.frontend.components.definition_text import extract_definitions, take_over_label

    # A flow has steps (it also has a description, which would make it a skill)
    assert extract_definitions(f"````markdown\n{FLOW}````") == [("flow", FLOW)]
    # The flow's own python block stays inside; the task after it is a file of its own
    answer = f"The flow:\n\n````markdown\n{FLOW}````\n\nAnd the task:\n\n````markdown\n{TASK}````\nDone."
    assert extract_definitions(answer) == [("flow", FLOW), ("task", TASK)]
    # Three backticks around both: each file ends at its own closing fence
    answer = f"```markdown\n{TASK}```\ntext\n```markdown\n{TASK.replace('Report text', 'Other')}```\n"
    assert [kind for kind, _ in extract_definitions(answer)] == ["task", "task"]
    assert "Other" not in extract_definitions(answer)[0][1]
    assert take_over_label("flow", "Weekly report")[0] == "Flow editor"
    assert take_over_label("task", "Report text", several=True)[0] == "Task inspector: Report text"


def test_a_task_whose_yaml_does_not_load_is_still_offered():
    """A model's 'description: Sorts mail: todo or later' breaks the YAML;
    the file is still a task of its name, so it can be taken over and its
    mistake shown, and the flow check gets it along."""
    from visual_agent_forge.frontend.components.definition_text import extract_definitions, name_of

    answer = ("The flow:\n\n```\n---\nname: f\nsteps: []\n---\n```\n\n```\n---\nname: classify_mail\n"
              "description: Sorts a mail: todo or later\ninput_variables:\n  - text\n---\nSort {{ text }}\n```\n")
    found = extract_definitions(answer)
    assert [kind for kind, _ in found] == ["flow", "task"]
    assert name_of(found[1][1]) == "classify_mail" and "Sort {{ text }}" in found[1][1]
