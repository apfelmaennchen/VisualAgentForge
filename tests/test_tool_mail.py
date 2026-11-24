"""IMAP and SMTP tools against in-memory fakes (no mail server needed)."""

import email
import re
from email.message import EmailMessage

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import imap_tool, smtp_tool
from visual_agent_forge.backend.forge.tools.library.imap_tool import (
    check_uid,
    clean_criteria,
    decode_folder,
    encode_folder,
    imap_create_folder,
    imap_delete_email,
    imap_download_attachments,
    imap_list_folders,
    imap_move_email,
    imap_read_emails,
    imap_set_flags,
    parse_list_line,
)
from visual_agent_forge.backend.forge.tools.library.smtp_tool import smtp_send_email


def make_mail(subject, body="Hello", attachments=(), sender="Anna <anna@example.com>"):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, "me@example.com", subject
    msg["Date"] = "Mon, 21 Sep 2026 10:00:00 +0200"
    msg.set_content(body)
    for name, data in attachments:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return msg.as_bytes()


class FakeIMAP:
    """Just enough IMAP for the tools: folders with UID-addressed messages."""

    def __init__(self, capabilities=("IMAP4REV1", "MOVE", "UIDPLUS")):
        self.capabilities = capabilities
        self.folders = {"INBOX": {}, "Papierkorb": {}, "Archiv/Kunden": {}, "Gelöschte Elemente": {}}
        self.flags: dict[tuple[str, int], set[str]] = {}
        self.selected = None
        self.commands = []
        self.next_uid = 100

    def add(self, folder, raw):
        self.next_uid += 1
        self.folders[folder][self.next_uid] = raw
        return self.next_uid

    # connection
    def login(self, user, password):
        return "OK", [b"logged in"]

    def close(self):
        self.selected = None

    def logout(self):
        return "BYE", []

    # mailbox commands
    def _name(self, quoted):
        return decode_folder(quoted[1:-1].replace('\\"', '"').replace("\\\\", "\\"))

    def list(self):
        lines = []
        for name in self.folders:
            flags = r"(\HasNoChildren \Trash)" if name == "Papierkorb" else r"(\HasNoChildren)"
            lines.append(f'{flags} "/" {encode_folder(name)}'.encode())
        return "OK", lines

    def select(self, mailbox, readonly=False):
        name = self._name(mailbox)
        if name not in self.folders:
            return "NO", [b"no such folder"]
        self.selected = name
        return "OK", [str(len(self.folders[name])).encode()]

    def create(self, mailbox):
        if self._name(mailbox) in self.folders:
            return "NO", [b"[ALREADYEXISTS] Mailbox already exists"]
        self.folders[self._name(mailbox)] = {}
        return "OK", [b"created"]

    def uid(self, command, *args):
        self.commands.append((command, args))
        box = self.folders[self.selected]
        if command == "SEARCH":
            criteria = args[-1].decode() if isinstance(args[-1], bytes) else args[-1]
            match = re.match(r"UID ([\d,]+)$", criteria)
            wanted = {int(u) for u in match.group(1).split(",")} if match else None
            uids = [u for u in box if wanted is None or u in wanted]
            return "OK", [" ".join(map(str, uids)).encode()]
        target_set = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
        assert re.fullmatch(r"\d+(,\d+)*", target_set), f"not an explicit UID set: {target_set}"
        uid_list = [int(u) for u in target_set.split(",")]
        if command in ("MOVE", "COPY", "STORE", "EXPUNGE") and len(uid_list) > 1:
            for single in uid_list:
                self.uid(command, str(single).encode(), *args[1:])
            self.commands.append(("batch", (command, len(uid_list))))
            return "OK", [b"done"]
        uid = uid_list[0]
        if command == "FETCH":
            if uid not in box:
                return "OK", [None]
            raw = box[uid]
            if args[1] == "(RFC822.SIZE)":
                return "OK", [f"1 (UID {uid} RFC822.SIZE {len(raw)})".encode()]
            structure = ' BODYSTRUCTURE (("application" "pdf" ("name" "a.pdf") NIL NIL "base64" 10 NIL ("attachment")))' if b"filename" in raw else ""
            body = raw if "BODY.PEEK[]" in args[1] else raw.split(b"\n\n", 1)[0] + b"\n\n"
            return "OK", [(f"1 (UID {uid} RFC822.SIZE {len(raw)}{structure} BODY[] {{{len(body)}}}".encode(), body), b")"]
        if command in ("MOVE", "COPY"):
            target = self._name(args[1])
            if target not in self.folders:  # what servers answer (RFC 3501)
                return "NO", [b"[TRYCREATE] Mailbox doesn't exist: " + target.encode()]
            self.folders[target][uid] = box[uid]
            if command == "MOVE":
                del box[uid]
            return "OK", [b"done"]
        if command == "STORE":
            flags = self.flags.setdefault((self.selected, uid), set())
            names = set(args[2].strip("()").split())
            flags |= names if args[1].startswith("+") else set()
            flags -= names if args[1].startswith("-") else set()
            return "OK", [b"stored"]
        if command == "EXPUNGE":
            if r"\Deleted" in self.flags.get((self.selected, uid), set()):
                del box[uid]
            return "OK", [b"expunged"]
        raise AssertionError(command)


@pytest.fixture
def imap(workbench, monkeypatch):
    fake = FakeIMAP()
    workbench.project.env_vars = {"IMAP_SERVER": "imap.x", "IMAP_USER": "me", "IMAP_PASSWORD": "pw"}
    monkeypatch.setattr(imap_tool.imaplib, "IMAP4_SSL", lambda *a, **k: fake)
    return fake


# --- helpers -------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["INBOX", "Gelöschte Elemente", "A&B", "Ärger/Überblick", 'say "hi"'])
def test_folder_names_roundtrip(name):
    encoded = encode_folder(name)
    assert encoded.isascii()
    assert decode_folder(encoded[1:-1].replace('\\"', '"').replace("\\\\", "\\")) == name


def test_known_utf7_encoding():
    assert encode_folder("Gelöschte Elemente") == '"Gel&APY-schte Elemente"'
    assert parse_list_line(r'(\HasNoChildren \Trash) "/" "Gel&APY-schte Elemente"') == (
        {"\\hasnochildren", "\\trash"}, "Gelöschte Elemente")
    assert parse_list_line('() "." Drafts') == (set(), "Drafts")


@pytest.mark.parametrize("bad", ["1:*", "1,2", "*", "abc", "", "5 6"])
def test_ids_must_be_single_uids(bad):
    with pytest.raises(ValueError):
        check_uid(bad)
    assert check_uid(" 42 ") == b"42"


def test_criteria_cannot_inject_commands():
    assert clean_criteria('ALL\r\nA1 DELETE "INBOX"') == 'ALL A1 DELETE "INBOX"'
    assert clean_criteria("") == "ALL"


# --- IMAP tools ------------------------------------------------------------------------


def test_read_emails_newest_first_with_body_and_attachment_hint(workbench, imap):
    imap.add("INBOX", make_mail("First"))
    second = imap.add("INBOX", make_mail("Invoice", "Please pay", [("inv.pdf", b"%PDF")]))
    result = run_tool(imap_read_emails, workbench.project, include_body=True)
    assert not result.is_error, result
    assert result.index("Invoice") < result.index("First")
    assert f"ID: {second}" in result and "[has attachments]" in result and "Please pay" in result
    assert imap.commands[0][0] == "SEARCH"  # UID commands only

    only_one = run_tool(imap_read_emails, workbench.project, limit=1)
    assert "First" not in only_one and "2 emails match" in only_one


def test_unknown_folder_is_a_clear_error(workbench, imap):
    result = run_tool(imap_read_emails, workbench.project, folder="Nope")
    assert result.is_error and "imap_list_folders" in result


def test_creating_a_folder_that_exists_is_fine(workbench, imap):
    """A flow creates its folders on every run (qwen3.8:27b's mail triage
    did): the second run must not fail on a folder the first created."""
    first = run_tool(imap_create_folder, workbench.project, folder_name="VAF/ToDo")
    again = run_tool(imap_create_folder, workbench.project, folder_name="VAF/ToDo")
    assert first == "Folder 'VAF/ToDo' created." and not again.is_error
    assert again == "Folder 'VAF/ToDo' already exists."


def test_list_folders_shows_special_use(workbench, imap):
    result = run_tool(imap_list_folders, workbench.project)
    assert "- Papierkorb (Trash)" in result and "- Gelöschte Elemente" in result  # text for the model
    data = run_tool(imap_list_folders, workbench.project, json_output=True).data  # a flow's data
    assert {"name": "Papierkorb", "special": "Trash"} in data["folders"]


def test_download_attachments_into_session_without_overwriting(workbench, imap):
    uid = imap.add("INBOX", make_mail("Docs", attachments=[("../../evil.sh", b"rm -rf"), ("c.txt", b"new")]))
    result = run_tool(imap_download_attachments, workbench.project, email_id=str(uid))
    assert not result.is_error, result
    own = workbench.root / "s1" / "child"
    assert (own / "evil.sh").read_bytes() == b"rm -rf"
    assert not (workbench.root / "evil.sh").exists()
    assert (own / "c.txt").read_text() == "c"  # existing file kept
    assert (own / "c_1.txt").read_bytes() == b"new"
    assert "workbench/s1/child/c_1.txt" in result


def test_move_uses_uid_move_or_copy_and_expunge(workbench, imap):
    uid = imap.add("INBOX", make_mail("Move me"))
    run_tool(imap_move_email, workbench.project, email_ids=[str(uid)], target_folder="Archiv/Kunden")
    assert uid in imap.folders["Archiv/Kunden"] and uid not in imap.folders["INBOX"]

    imap.capabilities = ("IMAP4REV1", "UIDPLUS")
    uid2 = imap.add("INBOX", make_mail("Move me too"))
    result = run_tool(imap_move_email, workbench.project, email_ids=str(uid2), target_folder="Gelöschte Elemente")
    assert not result.is_error, result
    assert uid2 in imap.folders["Gelöschte Elemente"] and uid2 not in imap.folders["INBOX"]
    assert [c for c, _ in imap.commands[-3:]] == ["COPY", "STORE", "EXPUNGE"]


def test_an_agent_moving_to_a_missing_folder_is_told_to_create_it(workbench, imap):
    """A typo must not make a folder: the agent creates it on purpose."""
    uid = imap.add("INBOX", make_mail("Move me"))
    result = run_tool(imap_move_email, workbench.project, email_ids=[str(uid)], target_folder="Archiv/Kundne")
    assert "There is no folder 'Archiv/Kundne'" in str(result) and "imap_create_folder" in str(result)
    assert "Archiv/Kundne" not in imap.folders and uid in imap.folders["INBOX"]


def test_delete_moves_to_the_trash_found_by_flag(workbench, imap):
    uid = imap.add("INBOX", make_mail("Spam"))
    other = imap.add("INBOX", make_mail("Keep"))
    result = run_tool(imap_delete_email, workbench.project, email_ids=[str(uid)])
    assert "Papierkorb" in result
    assert uid in imap.folders["Papierkorb"] and other in imap.folders["INBOX"]


def test_range_ids_are_refused_before_touching_the_server(workbench, imap):
    imap.add("INBOX", make_mail("A"))
    result = run_tool(imap_delete_email, workbench.project, email_ids=["1:*"])
    assert result.is_error and "Invalid email ID" in result
    assert imap.commands == []


def test_delete_a_batch_with_one_command_and_report_missing_ids(workbench, imap):
    spam = [imap.add("INBOX", make_mail(f"Spam {i}")) for i in range(10)]
    keep = imap.add("INBOX", make_mail("Keep"))
    ids = [str(u) for u in spam] + ["999", str(spam[0])]  # an unknown and a duplicate
    result = run_tool(imap_delete_email, workbench.project, email_ids=ids)
    assert not result.is_error, result
    assert result.startswith("Moved to 'Papierkorb': 10 emails:") and "Not found: 999." in result
    assert all(u in imap.folders["Papierkorb"] for u in spam) and keep in imap.folders["INBOX"]
    assert ("batch", ("MOVE", 10)) in imap.commands  # one MOVE for all ten


def test_move_and_flag_batches(workbench, imap):
    a, b = imap.add("INBOX", make_mail("A")), imap.add("INBOX", make_mail("B"))
    result = run_tool(imap_move_email, workbench.project, email_ids=f"{a}, {b}", target_folder="Archiv/Kunden")
    assert "Moved from 'INBOX' to 'Archiv/Kunden': 2 emails" in result
    c, d = imap.add("INBOX", make_mail("C")), imap.add("INBOX", make_mail("D"))
    result = run_tool(imap_set_flags, workbench.project, email_ids=[str(c), str(d)], flag="\\Seen")
    assert "Flag \\Seen added to 2 emails" in result
    assert "\\Seen" in imap.flags[("INBOX", c)] and "\\Seen" in imap.flags[("INBOX", d)]


def test_nothing_found_touches_nothing(workbench, imap):
    result = run_tool(imap_delete_email, workbench.project, email_ids=["998", "999"])
    assert result == "Deleted 0 emails. Not found: 998, 999."
    assert [c for c, _ in imap.commands] == ["SEARCH"]


@pytest.mark.parametrize("ids,message", [
    (["1", "1:*"], "Invalid email ID '1:*'"),
    ("1,2:5", "Invalid email ID '2:5'"),
    ([], "No email ID given"),
    ([str(i) for i in range(51)], "at most 50 per call"),
])
def test_batch_ids_are_checked_one_by_one(workbench, imap, ids, message):
    result = run_tool(imap_delete_email, workbench.project, email_ids=ids)
    assert result.is_error and message in result
    assert imap.commands == []


def test_set_flags(workbench, imap):
    uid = imap.add("INBOX", make_mail("Flag me"))
    run_tool(imap_set_flags, workbench.project, email_ids=[str(uid)], flag="\\Flagged")
    assert "\\Flagged" in imap.flags[("INBOX", uid)]


def test_missing_configuration(workbench, monkeypatch):
    monkeypatch.setattr(imap_tool.imaplib, "IMAP4_SSL", lambda *a, **k: pytest.fail("no connect"))
    assert "IMAP is not configured" in run_tool(imap_list_folders, workbench.project)


# --- SMTP --------------------------------------------------------------------------------


class FakeSMTP:
    sent: list = []

    def __init__(self, *args, **kwargs):
        pass

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message, from_addr=None, to_addrs=None):
        FakeSMTP.sent.append((message, from_addr, to_addrs))
        return {}

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def smtp(workbench, monkeypatch):
    FakeSMTP.sent = []
    workbench.project.env_vars = {
        "SMTP_SERVER": "smtp.x", "SMTP_USER": "me@example.com", "SMTP_PASSWORD": "pw",
        "SMTP_SENDER_EMAIL": "Stefan <me@example.com>",
    }
    monkeypatch.setattr(smtp_tool.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def test_send_with_attachment_and_html(workbench, smtp):
    result = run_tool(
        smtp_send_email, workbench.project,
        to_addresses=["Anna <anna@example.com>"], cc_addresses=["bob@example.com"],
        subject="Angebot über 5 €", body="<p>Hallo</p><p>anbei</p>", is_html=True, attachments=["c.txt", "a.txt"],
    )
    assert not result.is_error, result
    message, sender, recipients = smtp.sent[0]
    assert sender == "me@example.com" and recipients == ["anna@example.com", "bob@example.com"]
    parsed = email.message_from_bytes(message.as_bytes(), policy=email.policy.default)
    assert parsed["Subject"] == "Angebot über 5 €" and parsed["From"] == "Stefan <me@example.com>"
    names = [p.get_filename() for p in parsed.iter_attachments()]
    assert names == ["c.txt", "a.txt"]
    assert "Hallo" in parsed.get_body(("plain",)).get_content()


@pytest.mark.parametrize("attachment", ["{outside}/secret.txt", "/etc/passwd", "../../s2/secret.txt", "link.txt"])
def test_files_outside_the_workbench_cannot_be_attached(workbench, smtp, attachment):
    result = run_tool(
        smtp_send_email, workbench.project, to_addresses=["a@example.com"], subject="x", body="x",
        attachments=[attachment.format(outside=workbench.outside)],
    )
    assert result.is_error and not smtp.sent


@pytest.mark.parametrize(
    "args",
    [
        {"subject": "Hi\r\nBcc: victim@example.com"},
        {"to_addresses": ["a@example.com\r\nBcc: v@example.com"]},
        {"to_addresses": ["not-an-address"]},
        {"to_addresses": []},
        {"to_addresses": [f"u{i}@example.com" for i in range(21)]},
    ],
)
def test_invalid_input_is_refused(workbench, smtp, args):
    call = {"to_addresses": ["a@example.com"], "subject": "x", "body": "x", **args}
    result = run_tool(smtp_send_email, workbench.project, **call)
    assert result.is_error and not smtp.sent


def test_flows_get_mails_and_attachments_as_data(workbench, imap):
    imap.add("INBOX", make_mail("First"))
    uid = imap.add("INBOX", make_mail("Invoice", "Please pay", [("inv.pdf", b"%PDF")]))
    data = run_tool(imap_read_emails, workbench.project, json_output=True, include_body=True).data
    assert data["matches"] == 2 and [m["subject"] for m in data["emails"]] == ["Invoice", "First"]
    first = data["emails"][0]
    assert first["email_id"] == str(uid) and first["has_attachments"] and "Please pay" in first["body"]

    saved = run_tool(imap_download_attachments, workbench.project, json_output=True, email_id=str(uid)).data
    assert saved == {"files": ["inv.pdf"], "paths": ["workbench/s1/child/inv.pdf"], "skipped": []}
