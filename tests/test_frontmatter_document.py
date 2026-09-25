"""FrontmatterDocument: path based edits that preserve everything else."""

import pytest

from visual_agent_forge.frontend.components.frontmatter_document import (
    FrontmatterDocument,
    FrontmatterError,
)

FLOW = '''---
# Flow header comment
name: Demo
steps:
  - id: first   # inline comment
    type: agent
    agent_id: "default_agent"
    inputs:
      topic: "{{ topic }}"
  - id: second
    type: script
    script: hello
---

Body.
'''


def test_unchanged_document_is_byte_exact():
    assert FrontmatterDocument(FLOW).text == FLOW


def test_set_keeps_quote_style_and_comments():
    doc = FrontmatterDocument(FLOW)
    doc.set(["steps", 0, "inputs", "topic"], "{{ inputs.topic }}")
    doc.set(["steps", 0, "agent_id"], "research_agent")
    assert doc.text == FLOW.replace('"{{ topic }}"', '"{{ inputs.topic }}"').replace(
        '"default_agent"', '"research_agent"'
    )


def test_set_creates_missing_parents_and_new_keys_are_appended():
    doc = FrontmatterDocument(FLOW)
    doc.set(["steps", 1, "inputs", "word"], "{{ steps.first }}")
    assert "    script: hello\n    inputs:\n      word: \"{{ steps.first }}\"\n---" in doc.text


def test_move_insert_remove_steps():
    doc = FrontmatterDocument(FLOW)
    doc.move(["steps"], 1, 0)
    assert [s["id"] for s in doc.get(["steps"])] == ["second", "first"]
    assert "  - id: first   # inline comment" in doc.text

    doc.insert(["steps"], 1, {"id": "middle", "type": "script", "script": "x"})
    assert [s["id"] for s in doc.get(["steps"])] == ["second", "middle", "first"]
    assert "  - id: middle\n    type: script\n    script: x\n" in doc.text

    doc.remove(["steps"], 0)
    assert [s["id"] for s in doc.get(["steps"])] == ["middle", "first"]
    assert doc.text.startswith("---\n# Flow header comment\nname: Demo\n")
    assert doc.text.endswith("---\n\nBody.\n")


def test_delete_and_rename_key():
    doc = FrontmatterDocument(FLOW)
    doc.rename_key(["steps", 0, "inputs", "topic"], "subject")
    doc.delete(["steps", 1, "script"])
    assert doc.get(["steps", 0, "inputs"]) == {"subject": "{{ topic }}"}
    assert "script" not in doc.get(["steps", 1])


def test_parse_error_keeps_previous_state():
    doc = FrontmatterDocument(FLOW)
    with pytest.raises(FrontmatterError):
        doc.set_text("---\nname: [unclosed\n---\n")
    assert doc.text == FLOW
    with pytest.raises(FrontmatterError):
        doc.set_text("no frontmatter at all")


def test_to_plain_is_pydantic_friendly():
    plain = FrontmatterDocument(FLOW).to_plain()
    assert plain["steps"][0]["agent_id"] == "default_agent"
    assert type(plain["steps"][0]["agent_id"]) is str


SPACED = """---
steps:
  - id: a
    inputs:
      topic: x   # note

  - id: b
    inputs:
      q: y

  - id: c
---
"""


def test_new_keys_go_before_the_blank_line_between_steps():
    doc = FrontmatterDocument(SPACED)
    doc.set(["steps", 0, "inputs", "lang"], "de")
    doc.set(["steps", 1, "inputs", "more"], "{{ x }}")
    doc.set(["steps", 1, "extra"], {"k": "v"})
    assert doc.text == """---
steps:
  - id: a
    inputs:
      topic: x   # note
      lang: de

  - id: b
    inputs:
      q: y
      more: "{{ x }}"
    extra:
      k: v

  - id: c
---
"""
