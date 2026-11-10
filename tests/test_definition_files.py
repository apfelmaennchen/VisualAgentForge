"""New/delete helpers for agents, tasks and flows (frontend/components/definition_files.py)."""

from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.frontend.components.definition_files import (
    PROTECTED,
    definition_slug,
    flows_using,
    grouped_options,
    only_used_by,
    new_agent_text,
    new_task_text,
)
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument
from visual_agent_forge.frontend.components.task_inspector import undeclared_variables
from visual_agent_forge.schemas.flows import FlowConfig, FlowInfo


def test_slug():
    assert definition_slug("  Invoice Check! ") == "invoice_check"
    assert definition_slug("../etc/passwd") == "etc_passwd"
    assert definition_slug("???") == ""


def test_new_agent_is_a_valid_agent_file():
    doc = FrontmatterDocument(new_agent_text('Mail "triage" agent'))
    config = AgentConfig(**doc.data, system_prompt=doc.body)
    assert config.name == 'Mail "triage" agent'
    assert config.tools == [] and config.skills == []  # nothing allowed until chosen
    assert config.system_prompt.strip()


def test_new_task_declares_what_it_uses():
    text = new_task_text("Summary")
    doc = FrontmatterDocument(text)
    assert doc.get(["name"]) == "Summary"
    assert doc.get(["input_variables"]) == ["topic"]
    assert undeclared_variables(text) == []


def _flow(name, steps):
    return FlowInfo(
        id=name, name=name, file_name=f"{name}.md", file_path=f"/x/{name}.md",
        config=FlowConfig(id=name, name=name, steps=steps),
    )


def test_flows_using_finds_nested_steps():
    agent_step = {"id": "a", "type": "agent", "agent_id": "writer", "task_id": "draft"}
    flows = [
        _flow("plain", [agent_step]),
        _flow("looped", [{"id": "l", "type": "loop", "over": "{{ inputs.x }}", "steps": [agent_step]}]),
        _flow("branched", [{"id": "c", "type": "condition", "condition": "true", "else": [agent_step]}]),
        _flow("other", [{**agent_step, "agent_id": "reviewer", "task_id": "review"}]),
    ]
    assert flows_using(flows, "agents", "writer") == ["plain", "looped", "branched"]
    assert flows_using(flows, "tasks", "review") == ["other"]
    assert flows_using(flows, "flows", "plain") == []


def test_fallback_agent_is_protected():
    assert ("agents", "vaf_default") in PROTECTED


def test_deleting_a_flow_offers_what_only_it_uses():
    """Projects fill up with tasks and agents no flow uses once their flow
    is gone: the delete dialog offers those of the flow nothing else needs."""
    flows = [
        _flow("minutes", [{"id": "x", "type": "agent", "agent_id": "extractor", "task_id": "extract"},
                          {"id": "m", "type": "agent", "agent_id": "writer", "task_id": "mail"}]),
        _flow("letters", [{"id": "l", "type": "agent", "agent_id": "writer", "task_id": "letter"}]),
    ]
    assert only_used_by(flows, "minutes") == {"agents": ["extractor"], "tasks": ["extract", "mail"]}
    assert only_used_by(flows, "missing") == {"agents": [], "tasks": []}


def test_build_a_flow_leads_the_flow_list():
    """Where new flows come from: first, not between B and C."""
    labels = {"a": "Angebote", "vaf_build_flow": "Build a flow", "z": "Zeugnis"}
    paths = {"a": "a.md", "vaf_build_flow": "vaf_build_flow.md", "z": "zeugnis/z.md"}
    assert list(grouped_options(labels, paths, first="vaf_build_flow")) == ["vaf_build_flow", "a", "z"]
    assert list(grouped_options(labels, paths)) == ["a", "vaf_build_flow", "z"]
