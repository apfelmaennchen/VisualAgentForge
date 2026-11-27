"""Loader review: one frontmatter parser for agents, tasks and skills; ids
are file names, also of files in sub-folders of agents/ and tasks/ (to
keep what belongs together); a path is not an id; the agents API returns
404 instead of failing."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import agents as agents_endpoint
from visual_agent_forge.backend.core import agent_loader, skill_loader, task_loader
from visual_agent_forge.backend.core.frontmatter import split_frontmatter
from visual_agent_forge.backend.core.project_loader import get_current_project


def test_frontmatter_ends_at_its_own_line_only():
    meta, body = split_frontmatter('---\nname: x\ndescription: "a --- b"\n---\nBody\n---\nmore', "f.md")
    assert meta == {"name": "x", "description": "a --- b"} and body == "Body\n---\nmore"
    assert split_frontmatter("---\nname: x\n---", "f.md") == ({"name": "x"}, "")


@pytest.mark.parametrize("text, message", [
    ("no frontmatter", "missing YAML frontmatter"),
    ("---\n- a\n- b\n---\nbody", "must be a mapping"),
    ("---\nname: [unclosed\n---\nbody", "not valid YAML"),
])
def test_broken_frontmatter_names_the_file(text, message):
    with pytest.raises(ValueError, match=message) as err:
        split_frontmatter(text, "agents/broken.md")
    assert "agents/broken.md" in str(err.value)


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    for folder in (project.agents_dir, project.tasks_dir):
        (folder / "sub").mkdir(parents=True)
    (project.agents_dir / "writer.md").write_text(
        "---\nmodel: m\n---\nYou write.\n\n---\n\nMore rules.\n", encoding="utf-8"
    )
    (project.agents_dir / "sub" / "nested.md").write_text("---\nmodel: m\n---\nNested.\n", encoding="utf-8")
    (project.tasks_dir / "mail.md").write_text("---\nagent: old\ninput_variables: [text]\n---\nSum {{ text }}\n")
    (project.tasks_dir / "broken.md").write_text("no frontmatter")
    (project.tasks_dir / "sub" / "nested.md").write_text("---\nname: n\n---\nNested.\n")
    return project


def test_agent_file_and_system_prompt(project):
    agent_id, path = agent_loader.agent_file(project, "writer.md")
    config = agent_loader.load_from_file(path)
    assert agent_id == "writer" and config.name == "writer"  # the file name when there is no name
    # The whole body is the system prompt, also after a Markdown rule
    assert config.system_prompt == "You write.\n\n---\n\nMore rules."
    # Files in sub-folders count by their name, plus the built-in agents
    assert agent_loader.agent_ids(project.agents_dir) == ["nested", "trico", "vaf_builder", "vaf_flow_reviewer", "vaf_flow_writer", "writer"]
    assert agent_loader.agent_file(project, "nested")[1] == project.agents_dir / "sub" / "nested.md"
    # A path is not an id
    for bad in ("sub/nested", "../tasks/mail", "missing"):
        with pytest.raises(FileNotFoundError):
            agent_loader.agent_file(project, bad)


def test_tasks_list_what_can_run(project):
    tasks = task_loader.list_tasks(project.tasks_dir)
    # The broken one skipped; the one in a sub-folder by its name, with its path
    assert [(t.task_id, t.file_name) for t in tasks if not t.builtin] == [("mail", "mail.md"), ("nested", "sub/nested.md")]
    # Build a flow's tasks are built in: listed, marked, found by id
    assert {t.task_id for t in tasks if t.builtin} == {"vaf_draft_flow", "vaf_correct_flow", "vaf_review_flow"}
    assert task_loader.task_file(project.tasks_dir, "vaf_draft_flow").parent == task_loader.BUILTIN_TASKS_DIR
    config = tasks[0].config
    assert config.name == "mail" and config.input_variables == ["text"]
    assert task_loader.task_file(project.tasks_dir, "mail.md").name == "mail.md"
    assert task_loader.task_file(project.tasks_dir, "nested") == project.tasks_dir / "sub" / "nested.md"
    with pytest.raises(FileNotFoundError):
        task_loader.task_file(project.tasks_dir, "sub/nested")


def test_skills_use_the_same_parser(tmp_path):
    (tmp_path / "report").mkdir()
    (tmp_path / "report" / "SKILL.md").write_text("---\n- not a mapping\n---\nSteps\n")
    with pytest.raises(ValueError, match="must be a mapping"):
        skill_loader.load_from_file(tmp_path / "report" / "SKILL.md")
    # A broken project skill is skipped, the built-in ones stay
    assert "report" not in skill_loader.get_available_skills(tmp_path)
    assert "vaf_help" in skill_loader.get_available_skills(tmp_path)


def test_agents_api(project):
    app = FastAPI()
    app.include_router(agents_endpoint.router, prefix="/agents")
    app.dependency_overrides[get_current_project] = lambda: project
    client = TestClient(app)
    assert client.get("/agents").json() == {
        "agents": ["nested", "trico", "vaf_builder", "vaf_flow_reviewer", "vaf_flow_writer", "writer"], "count": 6,
        "builtin": ["trico", "vaf_builder", "vaf_flow_reviewer", "vaf_flow_writer"]}
    assert client.get("/agents/writer").json()["system_prompt"].endswith("More rules.")
    assert client.get("/agents/missing").status_code == 404
    assert client.get("/agents/sub/nested").status_code == 404
    (project.agents_dir / "bad.md").write_text("---\n- x\n---\n")
    assert client.get("/agents/bad").status_code == 422


def test_builtin_agents_and_project_copies(project):
    """Trico and vaf_builder ship with VAF; a project file of the same id
    replaces one, deleting it brings the built-in back."""
    app = FastAPI()
    app.include_router(agents_endpoint.router, prefix="/agents")
    app.dependency_overrides[get_current_project] = lambda: project
    client = TestClient(app)

    _, path = agent_loader.agent_file(project, "trico")
    assert path.parent == agent_loader.BUILTIN_AGENTS_DIR
    built_in = client.get("/agents/trico/file").json()
    assert built_in["builtin"] and not built_in["overridden"] and "You are Trico" in built_in["content"]
    assert client.get("/agents/trico").json()["session"] == "trico"

    (project.agents_dir / "trico.md").write_text("---\nname: trico\n---\nMy own Trico.\n", encoding="utf-8")
    copy = client.get("/agents/trico/file").json()
    assert copy["builtin"] and copy["overridden"] and "My own Trico." in copy["content"]
    assert client.get("/agents/writer/file").json() == {
        "agent_id": "writer", "content": (project.agents_dir / "writer.md").read_text(encoding="utf-8"),
        "builtin": False, "overridden": False}
    assert client.get("/agents/nobody/file").status_code == 404


def test_sub_folders_first_file_wins_and_hidden_folders_are_left_out(tmp_path, caplog):
    from visual_agent_forge.backend.core import definition_paths

    (tmp_path / "a" / "deep").mkdir(parents=True)
    (tmp_path / "_drafts").mkdir()
    (tmp_path / "x.md").write_text("top")
    (tmp_path / "a" / "x.md").write_text("nested twin")
    (tmp_path / "a" / "deep" / "y.task.md").write_text("deep")
    (tmp_path / "_drafts" / "z.md").write_text("draft")
    found = definition_paths.files_by_id(tmp_path, (".task",))
    # Nearer the top wins, the twin is logged; .task is not part of the id
    assert found == {"x": tmp_path / "x.md", "y": tmp_path / "a" / "deep" / "y.task.md"}
    assert "a/x.md" in caplog.text
    assert definition_paths.find(tmp_path, "y", (".task",)) == tmp_path / "a" / "deep" / "y.task.md"
    assert definition_paths.find(tmp_path, "z") is None  # in a "_" folder
    assert definition_paths.find(tmp_path, "a/x") is None and definition_paths.find(tmp_path, "../x") is None
    assert definition_paths.folder_of(tmp_path, found["y"]) == "a/deep"
    assert definition_paths.folder_of(tmp_path, found["x"]) == ""


def test_flows_in_sub_folders(tmp_path):
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService

    flows = tmp_path / "flows" / "hr"
    flows.mkdir(parents=True)
    (flows / "check.md").write_text("---\nname: Check\nsteps:\n  - id: a\n    type: script\n    script: echo hi\n---\n")
    loader = FlowLoaderService()
    info = loader.get_flow_info("check", tmp_path)
    assert info.id == "check" and info.file_name == "hr/check.md"
    assert [i.file_name for i in loader.list_flow_infos(tmp_path)] == ["hr/check.md", "vaf_build_flow.md"]
