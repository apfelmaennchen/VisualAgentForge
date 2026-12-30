"""UI-free logic of the flow editor."""

import pytest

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
    report = validate_flow(doc, "demo", agents=["vaf_default"], tasks=["websearch_task"])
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


def test_new_flow_template_is_valid_and_empty():
    doc = FrontmatterDocument(new_flow_text("My Flow"))
    assert validate_flow(doc, "my_flow").count == 0
    assert doc.get(["steps"]) == []  # no example step naming a task the project may lack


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
    def exprs(path):
        return [e for _, e in available_references(doc, path)]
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


BRANCH_FLOW = '''---
name: Branches
steps:
  - id: draft
    type: agent
    agent_id: a
    task_id: t
  - id: review
    type: hitl
    message: Check it
    form:
      - name: decision
        type: choice
        options: [approve, reject]
  - id: route
    type: condition
    condition: "steps.review.decision == 'approve'"
    then:
      - id: send
        type: agent
        agent_id: a
    else:
      - id: loop
        type: loop
        over: [1, 2]
        steps:
          - id: inner
            type: script
            script: s
---
'''


def test_branch_paths():
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import step_number
    assert list_path((2, "then", 0)) == ["steps", 2, "then"]
    assert list_path((2, "else", 0, 1)) == ["steps", 2, "else", 0, "steps"]
    assert doc_path((2, "else", 0, 1)) == ["steps", 2, "else", 0, "steps", 1]
    assert list_path((1, 0)) == ["steps", 1, "steps"]
    assert step_number((2, "then", 0)) == "3.then.1"
    doc = FrontmatterDocument(BRANCH_FLOW)
    assert doc.get(doc_path((2, "else", 0, 0)))["id"] == "inner"
    assert all_step_ids(doc) == {"draft", "review", "route", "send", "loop", "inner"}


def test_branch_validation_errors_land_on_branch_steps():
    report = validate_flow(FrontmatterDocument(BRANCH_FLOW), "f")
    # 'send' misses task_id
    assert any("task_id" in m for m in report.steps.get((2, "then", 0), [])), report.steps


def test_references_inside_branches_and_hitl_fields():
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import available_references
    doc = FrontmatterDocument(BRANCH_FLOW)
    in_then = [e for _, e in available_references(doc, (2, "then", 0))]
    assert "{{ steps.review.decision }}" in in_then  # HITL form fields are result fields
    assert "{{ steps.draft }}" in in_then
    assert "{{ steps.route }}" not in in_then  # the condition itself has no result yet
    in_loop = [e for _, e in available_references(doc, (2, "else", 0, 0))]
    assert "{{ item }}" in in_loop and "{{ steps.review }}" in in_loop


def test_new_condition_and_hitl_steps_refer_to_previous_step():
    cond = new_step("condition", set(), previous_id="draft")
    assert cond["condition"] == "steps.draft == 'yes'" and cond["then"] == [] and cond["else"] == []
    hitl = new_step("hitl", {"review_1"}, previous_id="draft")
    assert hitl["id"] == "review_2" and hitl["show"] == "{{ steps.draft }}"
    assert hitl["form"][0]["options"] == ["approve", "reject"]


def test_new_flow_step_and_loop_on_error_validate():
    doc = FrontmatterDocument()
    doc.set_text(new_flow_text("Demo"))
    doc.set(["steps"], [new_step("flow", set())])
    assert doc.get(["steps", 0, "id"]) == "sub_flow_1"
    report = validate_flow(doc, "demo")
    assert any("flow_ref" in e for e in report.steps[(0,)])  # a flow step needs its flow

    doc.set(["steps", 0, "flow_ref"], "other")
    loop = new_step("loop", {"sub_flow_1"}, previous_id="sub_flow_1")
    loop["on_error"] = "collect"
    loop["flow_ref"] = "other"  # the flow runs once per item instead of nested steps
    doc.append(["steps"], loop)
    assert validate_flow(doc, "demo").count == 0

    doc.set(["steps", 0, "on_error"], "continue")  # only loops have on_error
    assert (0,) in validate_flow(doc, "demo").steps


@pytest.mark.parametrize("text, value", [
    ('["a@b.de"]', ["a@b.de"]),
    ("['a@b.de', 'c@d.de']", ["a@b.de", "c@d.de"]),
    ('{"k": 1}', {"k": 1}),
    ("{{ steps.x.to }}", "{{ steps.x.to }}"),  # a template stays a template
    ("[draft] notes", "[draft] notes"),
    ("anna@example.com", "anna@example.com"),
])
def test_an_input_field_writes_a_list_as_a_list(text, value):
    """Shown as JSON, written back as what it is: a list became the text
    "['a@b.de']" when its field was edited, and the tool refused it."""
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import input_text, input_value

    assert input_value(text) == value
    if isinstance(value, list):
        assert input_value(input_text(value)) == value and input_text(value).startswith('["')


def test_on_error_options_carry_their_description():
    """A tooltip does not show while a select is open: the choice itself
    says what each option does."""
    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import OPTION_LABELS, labelled_options

    options = labelled_options("on_error", ["fail", "continue", "collect"])
    assert list(options) == ["fail", "continue", "collect"]  # the values stay
    assert options["collect"].startswith("collect: keep failures as entries")
    assert labelled_options("item_var", ["a"]) == ["a"]
    # The field shows the label up to its colon: it must be the value
    for key, labels in OPTION_LABELS.items():
        assert all(label.split(":")[0] == value for value, label in labels.items()), key
