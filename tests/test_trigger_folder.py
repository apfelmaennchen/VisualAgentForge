"""Folder triggers: which files count, the file in the run's work folder,
one run after the other, the baseline when switched on."""

import asyncio
import os
import time
from datetime import timedelta

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_folder, trigger_store
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowCheckFailed
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem

OLD = time.time() - 60  # a file written a minute ago


def watched(project_dir):
    """What `folder: inbox` watches."""
    return project_dir / ".forge" / "inbox" / "inbox"


def write(folder, name, content="x", mtime=OLD):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(content)
    os.utime(path, (mtime, mtime))
    return path


def write_flow(project, trigger_yaml, inputs_yaml=""):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "scans.md").write_text(
        f"---\nname: scans\n{inputs_yaml}triggers:\n{trigger_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )
    return FlowLoaderService().load_flow_by_id("scans", project.path).triggers[0]


# --- the field ------------------------------------------------------------------------------------

@pytest.mark.parametrize("folder", ["../outside", "a/../../b", "/etc", "C:/Users", "~/Downloads", ".forge/inbox/x",
                                    ".hidden", "scans/.git", ""])
def test_folders_outside_the_inbox_are_refused(folder):
    with pytest.raises(ValueError, match="folder.*inbox"):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"folder": folder}])


def test_the_folder_is_written_relative_to_the_inbox(tmp_path):
    """Transcripts and scans are temporary and private: under .forge, which
    git ignores; only the folder below the inbox is written, as nothing
    above it can be chosen."""
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[{"folder": "besprechungen/2026/"}]).triggers[0]
    assert trigger.spec == "besprechungen/2026"
    project = make_project(tmp_path)
    assert trigger_folder.folder_dir(project, trigger) == (tmp_path / ".forge" / "inbox" / "besprechungen" / "2026").resolve()


def test_folder_options_belong_to_folder_triggers():
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[
        {"folder": "./inbox/scans/", "pattern": ["*.pdf", "*.JPG"], "move": True, "input": "scan"}]).triggers[0]
    assert (trigger.id, trigger.kind, trigger.spec, trigger.patterns) == ("folder", "folder", "inbox/scans", ["*.pdf", "*.JPG"])
    with pytest.raises(ValueError, match="belong to a folder trigger"):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"every": "1h", "pattern": "*.pdf"}])


def test_flow_check_wants_the_file_input_declared(tmp_path):
    project = make_project(tmp_path)
    declared = [{"name": "file"}, {"name": "client", "required": True}]
    ok = FlowConfig(id="f", name="f", steps=[], inputs=declared,
                    triggers=[{"folder": "inbox", "inputs": {"client": "miller"}}])
    undeclared = FlowConfig(id="f", name="f", steps=[], inputs=declared,
                            triggers=[{"folder": "inbox", "input": "scan", "inputs": {"client": "m"}}])
    missing = FlowConfig(id="f", name="f", steps=[], inputs=declared, triggers=[{"folder": "inbox"}])

    def trigger_problems(config):
        return [p.message for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]

    assert trigger_problems(ok) == []
    assert "passes the file name as input 'scan': declare it" in trigger_problems(undeclared)[0]
    assert "'client' is required" in trigger_problems(missing)[0]


# --- the files --------------------------------------------------------------------------------------

def test_which_files_count(tmp_path):
    folder = watched(tmp_path)
    write(folder, "b.pdf", mtime=OLD + 1)
    write(folder, "a.PDF")
    write(folder, "note.txt")
    for name in (".DS_Store", "~$offer.docx", "big.pdf.part", "video.crdownload"):
        write(folder, name)
    (folder / "done").mkdir()
    assert [f.name for f in trigger_folder.list_files(folder, [])] == ["a.PDF", "note.txt", "b.pdf"]  # oldest first
    assert [f.name for f in trigger_folder.list_files(folder, ["*.pdf"])] == ["a.PDF", "b.pdf"]
    assert trigger_folder.list_files(tmp_path / "missing", []) == []


def test_a_file_is_ready_when_it_stopped_changing(tmp_path):
    folder = watched(tmp_path)
    write(folder, "old.pdf")
    write(folder, "fresh.pdf", mtime=time.time())
    files = trigger_folder.list_files(folder, [])
    assert trigger_folder.ready(files, {}, time.time()) == []  # first look: nothing known yet
    previous = {f.name: (f.size, f.mtime_ns) for f in files}
    assert [f.name for f in trigger_folder.ready(files, previous, time.time())] == ["old.pdf"]  # fresh: too new
    write(folder, "old.pdf", "grown")  # still being written
    grown = trigger_folder.list_files(folder, [])
    assert "old.pdf" not in [f.name for f in trigger_folder.ready(grown, previous, time.time())]


def test_place_copies_or_moves_with_a_free_name(tmp_path):
    source = write(watched(tmp_path), "scan.pdf", "one")
    target = tmp_path / "work"
    write(target, "scan.pdf", "taken")
    file = trigger_folder.list_files(watched(tmp_path), [])[0]
    copied = trigger_folder.place(file, target, move=False)
    assert copied.name == "scan (2).pdf" and copied.read_text() == "one" and source.exists()
    trigger_folder.undo(file, copied, moved=False)
    assert not copied.exists()
    moved = trigger_folder.place(file, target, move=True)
    assert moved.name == "scan (2).pdf" and not source.exists()
    trigger_folder.undo(file, moved, moved=True)
    assert source.read_text() == "one" and not moved.exists()


def test_seen_files(tmp_path):
    db = tmp_path / "project.db"
    trigger_store.mark_seen(db, "f", "t", ["a|1|1", "b|1|1"])
    assert trigger_store.unseen(db, "f", "t", ["a|1|1", "c|1|1"]) == {"c|1|1"}
    assert trigger_store.claim_file(db, "f", "t", "c|1|1") is True
    assert trigger_store.claim_file(db, "f", "t", "c|1|1") is False  # another process
    # A second ahead: Windows' clock ticks in ~15 ms, a file claimed just now
    # may carry the very same time
    later = service_module.now_utc() + timedelta(seconds=1)
    assert trigger_store.forget_gone(db, "f", "t", ["a|1|1"], older_than=later) == 2
    assert trigger_store.unseen(db, "f", "t", ["a|1|1", "b|1|1"]) == {"b|1|1"}


# --- the service ------------------------------------------------------------------------------------

async def until(condition, timeout=10.0):
    """Waits for the condition instead of a fixed time (slow CI machines)."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not reached in time"
        await asyncio.sleep(0.02)


@pytest.fixture
def started(monkeypatch, tmp_path):
    """Replaces the flow start: records the runs and saves them as running."""
    calls = []

    async def start(project, flow_id, request):
        calls.append((request.session_id, request.inputs))
        run = FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id=request.session_id,
                           status=FlowRunStatus.RUNNING)
        repo.save_run(project.db_path, run, run.model_dump_json())
        return run

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def finish_run(project, number):
    run = FlowRunState(execution_id=f"run-{number}", flow_id="scans", session_id="s", status=FlowRunStatus.COMPLETED)
    repo.save_run(project.db_path, run, run.model_dump_json())


def test_a_file_starts_a_run_with_a_copy_in_its_work_folder(tmp_path, started):
    project = make_project(tmp_path)
    trigger = write_flow(project, "  - folder: inbox\n    inputs: {client: miller}\n")
    source = write(watched(tmp_path), "scan.pdf", "PDF")
    file = trigger_folder.list_files(watched(tmp_path), [])[0]

    info = asyncio.run(TriggerService().fire_file(project, "scans", trigger, file))
    session, inputs = started[0]
    assert info.outcome == "started" and info.subject == "scan.pdf"
    assert inputs == {"client": "miller", "file": "scan.pdf"} and session.startswith("flow-scans-")
    assert (project.workbench_dir / session / "scan.pdf").read_text() == "PDF" and source.exists()
    assert trigger_store.recent(project.db_path, "scans")["folder"][0].subject == "scan.pdf"
    # The same file is not taken twice
    assert asyncio.run(TriggerService().fire_file(project, "scans", trigger, file)) is None


def test_move_and_a_run_that_does_not_start(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    trigger = write_flow(project, "  - folder: inbox\n    move: true\n    session: scans\n")
    source = write(watched(tmp_path), "scan.pdf", "PDF")
    file = trigger_folder.list_files(watched(tmp_path), [])[0]

    async def start(project, flow_id, request):
        raise FlowCheckFailed([FlowProblem(severity="error", message="Agent 'x' not found")])

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    info = asyncio.run(TriggerService().fire_file(project, "scans", trigger, file))
    # The file goes back where it was and is not taken again and again
    assert info.outcome == "failed" and "Agent 'x' not found" in info.reason
    assert source.read_text() == "PDF" and not (project.workbench_dir / "scans" / "scan.pdf").exists()
    assert trigger_store.unseen(project.db_path, "scans", "folder", [file.key]) == set()


def test_watching_the_folder(tmp_path, started, monkeypatch):
    """Switched on with one file there (left alone); two new files run one
    after the other."""
    monkeypatch.setattr(service_module, "FOLDER_POLL_SECONDS", 0.05)
    monkeypatch.setattr(trigger_folder, "SETTLE_SECONDS", 0)
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n    pattern: '*.pdf'\n    move: true\n")
    write(watched(tmp_path), "before.pdf")

    async def main():
        service = TriggerService()
        info = await service.set_enabled(project, "scans", "folder", True)
        write(watched(tmp_path), "first.pdf", mtime=OLD + 1)
        write(watched(tmp_path), "second.pdf", mtime=OLD + 2)
        write(watched(tmp_path), "notes.txt")
        await until(lambda: started and service._waiting.get(("p1", "scans", "folder")) == 1)
        await asyncio.sleep(0.2)  # a few more looks: the second file keeps waiting
        waiting = (await service.list(project, "scans"))[0].waiting
        runs_while_busy = len(started)
        finish_run(project, 1)
        await until(lambda: len(started) == 2)
        await service.stop()
        return info, waiting, runs_while_busy

    info, waiting, runs_while_busy = asyncio.run(main())
    assert info.enabled and info.kind == "folder" and info.move
    assert runs_while_busy == 1 and waiting == 1  # second.pdf waits for the first run
    assert [inputs["file"] for _, inputs in started] == ["first.pdf", "second.pdf"]
    assert sorted(p.name for p in watched(tmp_path).iterdir()) == ["before.pdf", "notes.txt"]


def test_fire_now_takes_the_oldest_new_file(tmp_path, started, monkeypatch):
    monkeypatch.setattr(trigger_folder, "SETTLE_SECONDS", 0)
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n")

    async def fire():
        return await TriggerService().fire_now(project, "scans", "folder")

    empty = asyncio.run(fire())
    assert empty.outcome == "skipped" and empty.reason == f"No folder {watched(tmp_path)}."
    write(watched(tmp_path), "b.pdf", mtime=OLD + 5)
    write(watched(tmp_path), "a.pdf")
    first = asyncio.run(fire())
    assert first.outcome == "started" and first.manual and first.subject == "a.pdf"
    busy = asyncio.run(fire())
    assert busy.outcome == "skipped" and "still running" in busy.reason


def test_a_run_waiting_for_a_review_lets_the_next_file_start(tmp_path, started, monkeypatch):
    """Three transcripts dropped at once: while the first waits for its
    review, the model would idle; the second runs up to its own review. A
    run still working, or a trigger with a fixed session, keeps the order."""
    monkeypatch.setattr(trigger_folder, "SETTLE_SECONDS", 0)
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n")
    write(watched(tmp_path), "a.txt", mtime=OLD + 1)
    write(watched(tmp_path), "b.txt", mtime=OLD + 2)

    async def fire():
        return await TriggerService().fire_now(project, "scans", "folder")

    assert asyncio.run(fire()).subject == "a.txt"
    assert "still running" in asyncio.run(fire()).reason  # working: b.txt waits
    run = FlowRunState(execution_id="run-1", flow_id="scans", session_id="s", status=FlowRunStatus.AWAITING_INPUT)
    repo.save_run(project.db_path, run, run.model_dump_json())
    assert asyncio.run(fire()).subject == "b.txt"


def test_a_deleted_folder_is_reported(tmp_path, started):
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n")

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "scans", "folder", True)  # creates the folder
        created = watched(tmp_path).is_dir()
        watched(tmp_path).rmdir()
        infos = await service.list(project, "scans")
        await service.stop()
        return created, infos

    created, infos = asyncio.run(main())
    assert created and "does not exist" in infos[0].problem


def test_switching_on_logs_the_folder_and_a_fire_says_why_nothing_is_new(tmp_path, started, monkeypatch):
    """The log names the folder watched, so a wrong path shows; a test fire
    explains files that were there before the switch."""
    monkeypatch.setattr(trigger_folder, "SETTLE_SECONDS", 0)
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n    pattern: '*.pdf'\n")
    write(watched(tmp_path), "before.pdf")
    write(watched(tmp_path), "notes.txt")

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "scans", "folder", True)
        fired = await service.fire_now(project, "scans", "folder")
        await service.stop()
        return fired

    logged = []
    monkeypatch.setattr(service_module.logger, "info", logged.append)
    fired = asyncio.run(main())
    folder = watched(tmp_path)
    switched = next(line for line in logged if "switched on" in line)
    assert f"watching {folder} every" in switched and "1 file(s) already there are left alone" in switched
    assert fired.outcome == "skipped"
    assert str(folder) in fired.reason and "1 file(s) there count as seen" in fired.reason
    assert "1 file(s) do not match *.pdf" in fired.reason


def test_a_fire_and_a_waiting_file_are_events(tmp_path, started, monkeypatch):
    """The run view listens instead of asking: a started run and a change of
    what the panel shows come as events on the flow's channel."""
    from visual_agent_forge.backend.core.job_broadcaster import broadcaster

    monkeypatch.setattr(trigger_folder, "SETTLE_SECONDS", 0)
    project = make_project(tmp_path)
    write_flow(project, "  - folder: inbox\n")
    channel = service_module.trigger_channel(project.id, "scans")

    async def main():
        queue = broadcaster.subscribe(channel)
        service = TriggerService()
        await service.set_enabled(project, "scans", "folder", True)
        write(watched(tmp_path), "a.pdf")
        fired = await service.fire_now(project, "scans", "folder")
        service._waiting[(project.id, "scans", "folder")] = 2
        service._waiting[(project.id, "scans", "folder")] = 2  # unchanged: no event
        await service.stop()
        broadcaster.unsubscribe(channel, queue)
        return fired, [queue.get_nowait() for _ in range(queue.qsize())]

    fired, events = asyncio.run(main())
    assert all(e.flow_id == "scans" and e.trigger_id == "folder" for e in events)
    assert [e.outcome for e in events].count(None) == 2  # switched on, files waiting
    started_events = [e for e in events if e.outcome == "started"]
    assert len(started_events) == 1 and started_events[0].execution_id == fired.execution_id
