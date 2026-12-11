"""Example packs: a new project gets the core, examples come on request,
and an update replaces only the files nobody changed."""

import asyncio
import json

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core import examples, project_loader
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.projects import CreateProjectRequest


def template_files():
    root = settings.TEMPLATES_DIR
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def test_every_template_file_belongs_to_the_core_or_a_pack():
    """A new file in the template must be reachable, else no project gets it."""
    covered = examples.resolve(examples.manifest()["core"]).files
    for name, pack in examples.packs().items():
        selection = examples.resolve(pack)
        assert not selection.missing, (name, selection.missing)
        covered |= selection.files
    assert template_files() - covered == set()


def test_the_core_has_no_mail_and_a_pack_brings_what_it_uses():
    core = examples.resolve(examples.manifest()["core"]).files
    assert "agents/vaf_default.md" in core and ".env.example" in core
    # vaf_default lists delegate_email, but the mail agent is a pack
    assert not any("email" in f for f in core)
    zeugnis = examples.resolve(examples.packs()["arbeitszeugnis"]).files
    # Found from the files: the agent of the flows, its skills, the sub-flows,
    # the sub-flow's agent, the script of a step, a task in a loop
    for rel in ("agents/arbeitszeugnis/zeugnis_pruefer.md", "agents/arbeitszeugnis/zeugnis_schreiber.md", "skills/arbeitszeugnis/zeugnis_form/references/recht.md",
                "flows/arbeitszeugnis/zeugnis_redigieren.md", "flows/proofread_text.md", "agents/proofreader.md",
                "scripts/zeugnis_gesamtformel.py", "tasks/arbeitszeugnis/zeugnis_satz_anpassen.md",
                "workbench/examples/zeugnis_testsatz.csv"):
        assert rel in zeugnis, rel


@pytest.mark.parametrize("pack", sorted(examples.packs()))
def test_each_pack_alone_passes_the_flow_check(tmp_path, pack):
    """The core plus one pack is a working project: every flow of it finds
    its agents, tasks, tools and sub-flows."""
    examples.install(tmp_path, [pack], with_core=True)
    project = make_project(tmp_path)
    for path in sorted((tmp_path / "flows").rglob("*.md")):
        flow = FlowLoaderService().load_flow_from_text(path.read_text(encoding="utf-8"), path.stem)
        errors = [p.message for p in check_flow(flow, project) if p.severity == "error"]
        assert not errors, (pack, path.name, errors)


def test_update_replaces_only_what_you_did_not_change(tmp_path, monkeypatch):
    examples.install(tmp_path, ["text"], with_core=True)
    assert examples.installed(tmp_path) == ["text"]
    proofreader, task = tmp_path / "agents" / "proofreader.md", tmp_path / "tasks" / "proofread_text.md"
    proofreader.write_text(proofreader.read_text() + "\n- Mein eigener Hinweis.\n", encoding="utf-8")
    # A newer template: both files changed there
    template = tmp_path / "template"
    import shutil
    shutil.copytree(settings.TEMPLATES_DIR, template)
    for rel in ("agents/proofreader.md", "tasks/proofread_text.md"):
        (template / rel).write_text((template / rel).read_text() + "\n<!-- v2 -->\n", encoding="utf-8")
    monkeypatch.setattr(settings, "TEMPLATES_DIR", template)

    result = examples.install(tmp_path, ["text"])
    assert result.updated == ["tasks/proofread_text.md"] and result.kept == ["agents/proofreader.md"]
    assert "v2" in task.read_text() and "Mein eigener Hinweis" in proofreader.read_text()
    forced = examples.install(tmp_path, ["text"], force=True)
    assert forced.updated == ["agents/proofreader.md"] and "v2" in proofreader.read_text()


def test_a_file_of_the_core_and_a_pack_is_reported_once(tmp_path):
    # example_review's flow names vaf_default, which the core brings too
    pack = next(name for name, entry in examples.packs().items()
                if "agents/vaf_default.md" in examples.resolve(entry).files)
    examples.install(tmp_path, [pack], with_core=True)
    default = tmp_path / "agents" / "vaf_default.md"
    default.write_text(default.read_text() + "\n- Mein eigener Hinweis.\n", encoding="utf-8")
    result = examples.install(tmp_path, [pack], with_core=True)
    assert result.kept == ["agents/vaf_default.md"]


def test_unknown_pack_is_refused(tmp_path):
    with pytest.raises(ValueError, match="Unknown example pack.*Packs: mail") as refused:
        examples.install(tmp_path, ["nope"])
    # A hidden pack is not offered in the message either
    assert "arbeitszeugnis" not in str(refused.value)


@pytest.fixture
def vaf_home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DIR", tmp_path)
    project_loader.invalidate_key_cache()
    yield tmp_path
    project_loader.invalidate_key_cache()


def test_a_new_project_gets_the_core_and_the_packs_asked_for(vaf_home):
    project_loader.create_new_project(CreateProjectRequest(name="A", slug="a", examples=["mail"]))
    folder = vaf_home / "projects" / "a"
    assert (folder / "agents" / "vaf_default.md").is_file() and (folder / "agents" / "email_manager.md").is_file()
    assert not (folder / "flows" / "arbeitszeugnis").exists() and not (folder / "agents" / "proofreader.md").exists()
    assert json.loads((folder / ".forge" / "examples.json").read_text())["packs"] == ["mail"]
    project_loader.create_new_project(CreateProjectRequest(name="B", slug="b"))
    # No flows of its own: Build a flow and its tasks are built in, not copied
    assert [p.name for p in (vaf_home / "projects" / "b" / "flows").rglob("*.md")] == []
    assert not (vaf_home / "projects" / "b" / "tasks" / "vaf_correct_flow.md").exists()
    with pytest.raises(ValueError, match="Unknown example pack"):
        project_loader.create_new_project(CreateProjectRequest(name="C", slug="c", examples=["nope"]))
    assert not (vaf_home / "projects" / "c").exists()  # nothing left behind


def test_the_api_lists_the_packs():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from visual_agent_forge.backend.api.v1.endpoints import projects

    app = FastAPI()
    app.include_router(projects.router, prefix="/projects")
    packs = TestClient(app).get("/projects/examples").json()
    assert {"name": "mail", "title": "Mail"}.items() <= packs[0].items()
    # A hidden pack (not part of the release) is not offered, still added by name
    assert [p["name"] for p in packs] == list(examples.listed())
    assert "arbeitszeugnis" in examples.packs() and "arbeitszeugnis" not in examples.listed()


def test_cli_adds_and_updates(vaf_home, capsys):
    from visual_agent_forge import cli

    project_loader.create_new_project(CreateProjectRequest(name="A", slug="a"))
    args = cli.build_parser().parse_args(["examples", "add", "weekend_trip", "--project", "a"])
    assert asyncio.run(args.func(args)) == cli.EXIT_OK
    assert "+ flows/weekend_trip.md" in capsys.readouterr().out
    args = cli.build_parser().parse_args(["examples", "list", "--project", "a"])
    asyncio.run(args.func(args))
    assert "* weekend_trip" in capsys.readouterr().out
    args = cli.build_parser().parse_args(["examples", "update", "--project", "a"])
    asyncio.run(args.func(args))
    assert "0 added, 0 updated, 0 kept" in capsys.readouterr().out


def test_a_work_file_of_a_pack_goes_into_the_workbench(tmp_path):
    """The serial letters' contact list is a work file, not knowledge to
    search: workbench/... in the template lands in .forge/workbench/."""
    examples.install(tmp_path, ["documents"], with_core=True)
    assert (tmp_path / ".forge" / "workbench" / "examples" / "contacts.csv").is_file()
    examples.install(tmp_path, ["arbeitszeugnis"])
    assert (tmp_path / ".forge" / "workbench" / "examples" / "zeugnis_testsatz.csv").is_file()
    assert not (tmp_path / "knowledge" / "examples" / "contacts.csv").exists()
    assert not (tmp_path / "workbench").exists()
