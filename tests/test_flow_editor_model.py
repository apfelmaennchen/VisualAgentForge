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


def test_script_blocks_find_replace_append():
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
        append_script,
        block_for_script,
        replace_block_code,
        script_blocks,
    )

    body = "Intro\n\n```python #pdate\ndef hello():\n    return 1\n```\n\nOutro\n"
    assert [b.functions for b in script_blocks(body)] == [["hello"]]
    assert block_for_script(body, "hello").index == 0
    assert block_for_script(body, "pdate").index == 0  # explicit tag
    assert block_for_script(body, "nope") is None

    changed = replace_block_code(body, 0, "def hello():\n    return 2")
    assert changed == body.replace("return 1", "return 2")

    added = append_script(changed, "shout", ["word", "not valid"])
    assert added.endswith("```python\ndef shout(word):\n"
                          "    # Arguments are the step's resolved inputs; the return value is the step result.\n"
                          "    return None\n```\n")
    assert block_for_script(added, "shout").index == 1
    assert "Outro\n\n```python" in added


def test_available_references_respect_scope():
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
        available_references,
    )

    doc = FrontmatterDocument('''---
name: F
steps:
  - id: a
    type: script
    script: x
    inputs:
      t: "{{ inputs.topic }}"
  - id: loop
    type: loop
    over: "{{ steps.a }}"
    item_var: company
    steps:
      - id: first
        type: script
        script: y
      - id: second
        type: script
        script: z
  - id: last
    type: script
    script: w
---
''')
    exprs = lambda path: [e for _, e in available_references(doc, path)]
    assert exprs((0,)) == ["{{ inputs.topic }}"]
    assert exprs((1, 1)) == [
        "{{ inputs.topic }}", "{{ steps.a }}",
        "{{ company }}", "{{ loop.index }}", "{{ steps.first }}",
    ]
    assert exprs((2,)) == ["{{ inputs.topic }}", "{{ steps.a }}", "{{ steps.loop }}"]


def test_references_offer_output_schema_fields():
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
        available_references,
        task_output_fields,
    )

    task = "---\nname: t\noutput_schema:\n  type: object\n  properties:\n    summary: {type: string}\n    score: {type: number}\n---\nx"
    assert task_output_fields(task) == ["summary", "score"]
    assert task_output_fields("---\nname: t\n---\nx") == []

    doc = FrontmatterDocument(
        "---\nname: F\nsteps:\n  - id: a\n    type: agent\n    agent_id: x\n    task_id: t\n"
        "  - id: b\n    type: script\n    script: s\n---\n"
    )
    exprs = [e for _, e in available_references(doc, (1,), {"t": ["summary", "score"]})]
    assert exprs == ["{{ steps.a }}", "{{ steps.a.summary }}", "{{ steps.a.score }}"]
