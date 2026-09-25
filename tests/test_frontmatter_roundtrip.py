"""Frontmatter files must survive a load/dump cycle unchanged, and a form
edit must only touch the edited value (comments, quotes, order stay)."""

from pathlib import Path

import pytest

from visual_agent_forge.frontend.components.frontmatter_document import (
    dump_yaml,
    join_frontmatter,
    make_round_trip_yaml,
    split_frontmatter,
)

TEMPLATES = Path(__file__).parents[1] / "src/visual_agent_forge/templates/project_template"
FILES = sorted(TEMPLATES.rglob("*.md"))


def round_trip(text: str, edit=None) -> str:
    yaml = make_round_trip_yaml()
    yaml_text, body = split_frontmatter(text)
    data = yaml.load(yaml_text)
    if edit:
        edit(data)
    return join_frontmatter(dump_yaml(yaml, data), body)


def test_templates_found():
    assert any(p.parent.name == "flows" for p in FILES)
    assert any(p.parent.name == "tasks" for p in FILES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_template_round_trip_is_byte_exact(path):
    text = path.read_text(encoding="utf-8")
    if split_frontmatter(text) is None:
        pytest.skip("no frontmatter")
    assert round_trip(text) == text


FLOW = '''---
# Flow header comment
name: Demo
description: A long description that is definitely longer than eighty characters so ruamel would wrap it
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

Body with trailing blank line.

'''


def test_edit_changes_only_the_edited_value():
    def edit(data):
        data["steps"][0]["agent_id"] = "research_agent"

    out = round_trip(FLOW, edit)
    expected = FLOW.replace('agent_id: "default_agent"', 'agent_id: "research_agent"')
    assert out == expected


def test_crlf_and_missing_frontmatter():
    assert split_frontmatter("---\r\nname: x\r\n---\r\nbody\r\n") == ("name: x\n", "body\n")
    assert split_frontmatter("no frontmatter here") is None
    assert split_frontmatter("---\n---\nbody") == ("", "body")
