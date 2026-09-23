"""UI-free logic of the flow editor."""

from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    all_step_ids,
    doc_path,
    list_path,
    new_flow_text,
    new_step,
    script_names,
    task_variables,
    validate_flow,
)
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument

FLOW = '''---
name: Demo
steps:
  - id: topics
    type: script
    script: get_topics
  - id: loop
    type: loop
    over: "{{ steps.topics }}"
    steps:
      - id: search
        type: agent
        agent_id: ghost
        task_id: websearch_task
      - id: broken
        type: agent
        concurrency: 0
---

```python
def get_topics():
    return []

def _helper():
    pass
```
'''


def test_paths():
    assert list_path((1,)) == ["steps"]
    assert doc_path((1, 0)) == ["steps", 1, "steps", 0]


def test_validation_maps_errors_to_nested_steps():
    doc = FrontmatterDocument(FLOW)
    report = validate_flow(doc, "demo", agents=["default_agent"], tasks=["websearch_task"])
    assert report.header == []
    assert report.steps[(1, 0)] == ["agent_id: no agent 'ghost' in agents/"]
    broken = report.steps[(1, 1)]
    assert any("concurrency" in e for e in broken)


def test_validation_reports_contract_errors_on_the_step():
    doc = FrontmatterDocument("---\nname: x\nsteps:\n  - id: a\n    type: agent\n---\n")
    report = validate_flow(doc, "x")
    assert report.steps[(0,)] == ["Agent step 'a' requires: agent_id, task_id."]


def test_script_names_and_task_variables():
    assert script_names(FrontmatterDocument(FLOW).body) == ["get_topics"]
    assert task_variables("---\nname: t\ninput_variables:\n  - topic\n  - lang\n---\nx") == ["topic", "lang"]
    assert task_variables("garbage") == []


def test_new_step_ids_are_unique():
    doc = FrontmatterDocument(FLOW)
    doc.append(["steps"], new_step("script", all_step_ids(doc)))
    doc.append(["steps"], new_step("script", all_step_ids(doc)))
    ids = [s["id"] for s in doc.get(["steps"])]
    assert ids[-2:] == ["script_step_1", "script_step_2"]


def test_new_flow_template_is_valid():
    doc = FrontmatterDocument(new_flow_text("My Flow"))
    assert validate_flow(doc, "my_flow").count == 0


def test_new_script_step_uses_first_inline_function():
    doc = FrontmatterDocument(FLOW)
    step = new_step("script", all_step_ids(doc), script_names(doc.body))
    assert step["script"] == "get_topics"
    assert new_step("script", set())["script"] == "my_script"
