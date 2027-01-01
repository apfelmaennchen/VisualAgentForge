"""Steps after a review that read the version from before it: a verifier
given the plan nobody approved. The check warns; reading the review's
field, another field of the step or both versions is no warning."""

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_draft import check_text

FLOW = """---
name: F
steps:
  - id: plan
    type: script
    script: plan
    execution_mode: python
  - id: listing
    type: script
    script: listing
    execution_mode: python
    inputs:
      tasks: "{{{{ steps.plan.tasks }}}}"
  - id: review
    type: hitl
    message: "Correct the plan."
    form:
      - name: tasks
        type: textarea
        default: "{{{{ steps.listing.text }}}}"
  - id: verify
    type: script
    script: verify
    execution_mode: python
    inputs:
      {read}
---
```python
def plan():
    return {{"tasks": ["a"], "owner": "Anna"}}

def listing(tasks):
    return {{"text": "\\n".join(tasks)}}

def verify(**values):
    return values
```
"""


def warnings(tmp_path, read):
    text = FLOW.format(read=read)
    return [p for p in check_text(text, make_project(tmp_path), "f") if "comes after review" in p.message]


@pytest.mark.parametrize("read, old", [
    ('text: "{{ steps.listing.text }}"', "steps.listing.text"),  # what the field showed
    ('tasks: "{{ steps.plan.tasks }}"', "steps.plan.tasks"),  # what the script made it from
    ('tasks: "{{ steps.plan.tasks.0 }}"', "steps.plan.tasks.0"),  # a part of it
])
def test_the_unedited_version_after_the_review_is_a_warning(tmp_path, read, old):
    found = warnings(tmp_path, read)
    assert [(p.severity, p.step_id) for p in found] == [("warning", "verify")]
    assert found[0].message.startswith(f"Step 'verify' comes after review 'review' but reads {old}, the version "
                                       "before the review (its field 'tasks' shows it)")
    assert "{{ steps.review.tasks }}" in found[0].message


@pytest.mark.parametrize("read", [
    'tasks: "{{ steps.review.tasks }}"',  # the edited version
    'owner: "{{ steps.plan.owner }}"',  # another field, not shown
    'plan: "{{ steps.plan }}"',  # the whole step around it: which part is used, the check cannot tell
    'before: "{{ steps.plan.tasks }}"\n      after: "{{ steps.review.tasks }}"',  # a comparison
])
def test_the_edited_version_or_another_field_is_no_warning(tmp_path, read):
    assert warnings(tmp_path, read) == []


def test_a_step_before_the_review_is_not_reported(tmp_path):
    # listing reads steps.plan.tasks before the review: that is how it is shown
    assert all(p.step_id != "listing" for p in warnings(tmp_path, 'x: "{{ steps.review.tasks }}"'))


def test_a_result_made_from_the_review_counts_as_the_edited_version(tmp_path):
    # Bibliography: the deletion inside a condition reads the review; the
    # report reads the condition's result beside the full list
    text = """---
name: F
steps:
  - id: listing
    type: script
    script: listing
    execution_mode: python
  - id: checked
    type: condition
    condition: "steps.listing.rows"
    then:
      - id: ask
        type: hitl
        message: "Tick what goes."
        form:
          - name: drop
            type: checklist
            items: "{{ steps.listing.rows }}"
            default: "{{ steps.listing.rows }}"
      - id: drop
        type: script
        script: drop
        execution_mode: python
        inputs:
          paths: "{{ steps.ask.drop }}"
  - id: report
    type: script
    script: report
    execution_mode: python
    inputs:
      rows: "{{ steps.listing.rows }}"
      {removed}
---
```python
def listing():
    return {"rows": ["a"]}

def drop(paths):
    return {"deleted": paths}

def report(rows, removed=None):
    return str(rows)
```
"""
    project = make_project(tmp_path)

    def found(removed):
        return [p.step_id for p in check_text(text.replace("{removed}", removed), project, "f")
                if "comes after review" in p.message]
    assert found('removed: "{{ steps.checked }}"') == []
    assert found("") == ["report"]
