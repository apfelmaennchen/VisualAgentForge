"""Mail triggers against an in-memory IMAP server: new mails by UID, the
run's inputs and attachments, one run after the other, baseline, moving."""

import asyncio
import re

import pytest

from flow_helpers import make_project
from test_tool_mail import FakeIMAP, make_mail
from visual_agent_forge.backend.forge.tools.library import imap_tool
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_mail, trigger_store
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowCheckFailed
from visual_agent_forge.backend.services.flows.trigger_mail import Cursor
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService, TriggerSetupError
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem

IMAP_ENV = {"IMAP_SERVER": "imap.x", "IMAP_USER": "me", "IMAP_PASSWORD": "pw"}
KEY = ("p1", "mails", "mail")


class MailIMAP(FakeIMAP):
    """FakeIMAP plus what the trigger needs: STATUS, UIDVALIDITY and
    'UID n:* <criteria>' searches."""

    def __init__(self):
        super().__init__()
        self.folders.update({"VAF/Invoices": {}, "VAF/Done": {}})
        self.validity = 7

    def status(self, mailbox, items):
        name = self._name(mailbox)
        if name not in self.folders:
            return "NO", [b"no such folder"]
        return "OK", [f'"{name}" (UIDNEXT {self.next_uid + 1} UIDVALIDITY {self.validity})'.encode()]

    def response(self, code):
        return code, [str(self.validity).encode()] if self.selected else [None]

    def uid(self, command, *args):
        if command == "SEARCH":
            criteria = args[-1].decode() if isinstance(args[-1], bytes) else args[-1]
            match = re.match(r"UID (\d+):\*\s*(.*)$", criteria)
            if match:
                self.commands.append((command, args))
                box = self.folders[self.selected]
                low, rest = int(match.group(1)), match.group(2)
                uids = [u for u in box if u >= low]
                sender = re.match(r'FROM "(.+)"', rest)
                if sender:
                    uids = [u for u in uids if sender.group(1).encode() in box[u]]
                if box and max(box) not in uids and not rest:
                    uids.append(max(box))  # IMAP: '*' is the highest UID, even below n
                return "OK", [" ".join(map(str, sorted(uids))).encode()]
        return super().uid(command, *args)


@pytest.fixture
def imap(monkeypatch):
    fake = MailIMAP()
    monkeypatch.setattr(imap_tool.imaplib, "IMAP4_SSL", lambda *a, **k: fake)
    return fake


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.env_vars = dict(IMAP_ENV)
    return project


@pytest.fixture
def started(monkeypatch):
    calls = []

    async def start(project, flow_id, request):
        calls.append((request.session_id, request.inputs))
        run = FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id=request.session_id or "s",
                           status=FlowRunStatus.RUNNING)
        repo.save_run(project.db_path, run, run.model_dump_json())
        return run

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def write_flow(project, trigger_yaml, inputs_yaml="inputs:\n  - name: subject\n  - name: attachments\n    type: list\n"):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "mails.md").write_text(
        f"---\nname: mails\n{inputs_yaml}triggers:\n{trigger_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )
    return FlowLoaderService().load_flow_by_id("mails", project.path).triggers[0]


def finish_run(project, number):
    run = FlowRunState(execution_id=f"run-{number}", flow_id="mails", session_id="s", status=FlowRunStatus.COMPLETED)
    repo.save_run(project.db_path, run, run.model_dump_json())


# --- the field and the check ------------------------------------------------------------------------

@pytest.mark.parametrize("trigger, message", [
    ({"mail": "  "}, "name a mail folder"),
    ({"mail": "INBOX", "poll": "30s"}, "poll: '30s'"),
    ({"every": "1h", "move_to": "Done"}, "belong to a mail trigger"),
    ({"mail": "INBOX", "search": "FROM x\nSTORE"}, "one line"),
])
def test_invalid_mail_triggers(trigger, message):
    with pytest.raises(ValueError, match=message):
        FlowConfig(id="f", name="f", steps=[], triggers=[trigger])


def test_flow_check_for_mail_triggers(project):
    def problems(inputs, env=IMAP_ENV):
        project.env_vars = dict(env)
        config = FlowConfig(id="f", name="f", steps=[], inputs=inputs, triggers=[{"mail": "INBOX"}])
        return [(p.severity, p.message) for p in check_flow(config, project)
                if (p.field or "").startswith("triggers.") and "anyone who writes" not in p.message]

    assert problems([{"name": "subject"}, {"name": "attachments", "type": "list"}]) == []
    assert problems([]) == []  # undeclared: the runs get every mail input
    assert "declares none of its inputs" in problems([{"name": "topic"}])[0][1]
    assert "'topic' is required" in problems([{"name": "subject"}, {"name": "topic", "required": True}])[0][1]
    severity, message = problems([{"name": "subject"}], env={})[0]
    assert severity == "warning" and "IMAP_SERVER" in message


# --- the mailbox ------------------------------------------------------------------------------------

def test_cursor():
    assert Cursor.parse("7:104") == Cursor("7", 104) and str(Cursor("7", 104)) == "7:104"
    assert Cursor.parse(None) is None and Cursor.parse("x") is None


def test_look_finds_new_mails_only(project, imap):
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[{"mail": "INBOX"}]).triggers[0]
    old = imap.add("INBOX", make_mail("old"))
    start = trigger_mail.baseline(project, trigger)
    assert start == Cursor("7", old)
    assert trigger_mail.look(project, trigger, start) == ("7", [])  # '*' returns the old one: filtered
    first, second = imap.add("INBOX", make_mail("a")), imap.add("INBOX", make_mail("b"))
    assert trigger_mail.look(project, trigger, start) == ("7", [first, second])
    imap.validity = 8  # the folder was recreated
    assert trigger_mail.look(project, trigger, start) == ("8", [])


def test_search_narrows_the_mails(project, imap):
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[
        {"mail": "INBOX", "search": 'FROM "billing@acme.com"'}]).triggers[0]
    start = trigger_mail.baseline(project, trigger)
    imap.add("INBOX", make_mail("newsletter", sender="news@shop.com"))
    bill = imap.add("INBOX", make_mail("invoice", sender="billing@acme.com"))
    assert trigger_mail.look(project, trigger, start)[1] == [bill]


def test_fetch_and_after_start(project, imap, tmp_path):
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[
        {"mail": "VAF/Invoices", "move_to": "VAF/Done", "mark_read": True}]).triggers[0]
    uid = imap.add("VAF/Invoices", make_mail("Invoice 4711", "Please pay", [("invoice.pdf", b"%PDF-1")]))
    mail = trigger_mail.fetch(project, trigger, uid, tmp_path / "run")
    assert (mail.subject, mail.body, mail.sender) == ("Invoice 4711", "Please pay", "Anna <anna@example.com>")
    assert [p.name for p in mail.attachments] == ["invoice.pdf"]
    assert (tmp_path / "run" / "invoice.pdf").read_bytes() == b"%PDF-1"
    assert mail.values("VAF/Invoices")["attachments"] == ["invoice.pdf"]
    trigger_mail.after_start(project, trigger, uid)
    assert uid in imap.folders["VAF/Done"] and uid not in imap.folders["VAF/Invoices"]
    assert ("STORE", (str(uid).encode(), "+FLAGS.SILENT", r"(\Seen)")) in imap.commands


def test_move_to_a_folder_that_is_not_there_creates_it(project, imap, tmp_path):
    """The flow's author named it: the trigger creates the folder instead of
    leaving every mail where it was."""
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[
        {"mail": "VAF/Invoices", "move_to": "VAF/Archive/2026"}]).triggers[0]
    uid = imap.add("VAF/Invoices", make_mail("Invoice 002/2026", "Please pay"))
    trigger_mail.after_start(project, trigger, uid)
    assert uid in imap.folders["VAF/Archive/2026"] and uid not in imap.folders["VAF/Invoices"]


# --- the service ------------------------------------------------------------------------------------

def test_switched_on_new_mails_start_runs_one_after_the_other(project, imap, started):
    trigger = write_flow(project, "  - mail: VAF/Invoices\n    move_to: VAF/Done\n")
    imap.add("VAF/Invoices", make_mail("before"))

    async def main():
        service = TriggerService()
        info = await service.set_enabled(project, "mails", "mail", True)
        await service.stop()  # the test looks itself instead of waiting for the poll
        first = imap.add("VAF/Invoices", make_mail("Invoice 1", attachments=[("one.pdf", b"1")]))
        imap.add("VAF/Invoices", make_mail("Invoice 2"))
        await service._look_mail(KEY, project, "mails", trigger)
        waiting = service._waiting[KEY]
        runs_while_busy = len(started)
        finish_run(project, 1)
        await service._look_mail(KEY, project, "mails", trigger)
        return info, first, waiting, runs_while_busy

    info, first, waiting, runs_while_busy = asyncio.run(main())
    assert info.enabled and info.kind == "mail" and info.move_to == "VAF/Done"
    assert runs_while_busy == 1 and waiting == 1
    assert [inputs["subject"] for _, inputs in started] == ["Invoice 1", "Invoice 2"]
    session, inputs = started[0]
    assert inputs == {"subject": "Invoice 1", "attachments": ["one.pdf"]}  # only declared inputs
    assert (project.workbench_dir / session / "one.pdf").read_bytes() == b"1"
    assert sorted(imap.folders["VAF/Done"]) == [first, first + 1]  # both moved, 'before' stayed
    assert [m for m in imap.folders["VAF/Invoices"].values()][0] == make_mail("before")
    fires = trigger_store.recent(project.db_path, "mails")["mail"]
    assert fires[0].subject == "Invoice 2 (Anna <anna@example.com>)"
    assert trigger_store.states(project.db_path)[("mails", "mail")].cursor == f"7:{first + 1}"


def test_undeclared_flow_gets_every_mail_input(project, imap, started):
    trigger = write_flow(project, "  - mail: INBOX\n    inputs: {priority: high}\n", inputs_yaml="")

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "mails", "mail", True)
        await service.stop()
        imap.add("INBOX", make_mail("Hi", "Text"))
        await service._look_mail(KEY, project, "mails", trigger)

    asyncio.run(main())
    inputs = started[0][1]
    assert set(inputs) == {"priority", "email_id", "mail_folder", "sender", "to", "subject", "date", "body",
                           "attachments"}
    assert inputs["body"] == "Text" and inputs["mail_folder"] == "INBOX" and inputs["priority"] == "high"


def test_a_mail_is_taken_once_by_two_processes(project, imap, started):
    trigger = write_flow(project, "  - mail: INBOX\n")
    uid = imap.add("INBOX", make_mail("once"))

    async def both():
        return await asyncio.gather(TriggerService().fire_mail(project, "mails", trigger, "7", uid),
                                    TriggerService().fire_mail(project, "mails", trigger, "7", uid))

    results = asyncio.run(both())
    assert sorted(r is None for r in results) == [False, True] and len(started) == 1


def test_a_run_that_does_not_start(project, imap, monkeypatch):
    trigger = write_flow(project, "  - mail: VAF/Invoices\n    move_to: VAF/Done\n    session: inbox\n")
    uid = imap.add("VAF/Invoices", make_mail("Invoice", attachments=[("x.pdf", b"x")]))

    async def start(project, flow_id, request):
        raise FlowCheckFailed([FlowProblem(severity="error", message="Agent 'x' not found")])

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    info = asyncio.run(TriggerService().fire_mail(project, "mails", trigger, "7", uid))
    assert info.outcome == "failed" and "Agent 'x' not found" in info.reason
    assert uid in imap.folders["VAF/Invoices"]  # not moved
    assert not (project.workbench_dir / "inbox" / "x.pdf").exists()  # no run to read it


def test_switching_on_without_mail_settings(project, imap):
    project.env_vars = {}
    write_flow(project, "  - mail: INBOX\n")

    async def main():
        service = TriggerService()
        with pytest.raises(TriggerSetupError, match="IMAP_SERVER"):
            await service.set_enabled(project, "mails", "mail", True)
        return await service.list(project, "mails")

    infos = asyncio.run(main())
    assert not infos[0].enabled and "IMAP_SERVER" in infos[0].problem


def test_unknown_mail_folder_cannot_be_switched_on(project, imap):
    write_flow(project, "  - mail: Nope\n")
    with pytest.raises(TriggerSetupError, match="'Nope' could not be opened"):
        asyncio.run(TriggerService().set_enabled(project, "mails", "mail", True))


def test_a_recreated_folder_starts_over(project, imap, started):
    trigger = write_flow(project, "  - mail: INBOX\n")

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "mails", "mail", True)
        await service.stop()
        imap.validity = 99
        imap.add("INBOX", make_mail("after recreate"))
        await service._look_mail(KEY, project, "mails", trigger)  # new baseline, no run

    asyncio.run(main())
    assert started == []
    assert trigger_store.states(project.db_path)[("mails", "mail")].cursor.startswith("99:")


def test_fire_now_takes_the_newest_mail_and_leaves_it(project, imap, started):
    write_flow(project, "  - mail: VAF/Invoices\n    move_to: VAF/Done\n")

    async def fire():
        return await TriggerService().fire_now(project, "mails", "mail")

    empty = asyncio.run(fire())
    assert empty.outcome == "skipped" and empty.reason == "No mail in 'VAF/Invoices'."
    imap.add("VAF/Invoices", make_mail("older"))
    newest = imap.add("VAF/Invoices", make_mail("newest"))
    info = asyncio.run(fire())
    assert info.outcome == "started" and info.manual and info.subject.startswith("newest")
    assert newest in imap.folders["VAF/Invoices"]  # a test leaves the mail where it is
    assert asyncio.run(fire()).outcome == "skipped"  # its run is still going
