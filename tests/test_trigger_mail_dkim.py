"""Mail triggers with `senders`: only those senders, each proven by a valid
DKIM signature of their domain (a From line alone can be forged). Signed
with a test key; the DNS answers come from the test, not the network."""

import asyncio
from pathlib import Path

import dkim
import dns.exception
import pytest

from test_trigger_mail import KEY, MailIMAP, finish_run, imap, project, started, write_flow  # noqa: F401
from test_tool_mail import make_mail
from visual_agent_forge.backend.services.flows import trigger_store
from visual_agent_forge.backend.services.flows.trigger_mail import SenderRefused, SenderUnchecked, check_sender
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService
from visual_agent_forge.schemas.flows import FlowConfig

DATA = Path(__file__).parent / "data"
# A key for these tests only (openssl genrsa 1024). git on Windows checks it out
# with \r\n line ends, and dkimpy then finds no PEM block in it
PRIVATE = (DATA / "dkim_test.key").read_bytes().replace(b"\r\n", b"\n")
PUBLIC = (DATA / "dkim_test.pub").read_text().strip()  # its public part as the DNS record has it


def signed(raw: bytes, domain: str = "example.com") -> bytes:
    return dkim.sign(raw, b"sel", domain.encode(), PRIVATE, include_headers=[b"from", b"to", b"subject"]) + raw


def dns_answers(domains=("example.com", "mail.example.com", "other.org")):
    keys = {f"sel._domainkey.{d}.".encode() for d in domains}
    return lambda name, timeout=5: f"v=DKIM1; k=rsa; p={PUBLIC}".encode() if name in keys else None


SENDERS = ["anna@example.com"]
MAIL = make_mail("Trico-Chat hi", "Hello", sender="Anna <anna@example.com>")


def test_a_signature_of_the_senders_domain_lets_the_mail_in():
    assert check_sender(signed(MAIL), SENDERS, dns_answers()) == "example.com"
    assert check_sender(signed(MAIL), ["@example.com"], dns_answers()) == "example.com"
    # The same owner: a subdomain signs for the domain
    assert check_sender(signed(MAIL, "mail.example.com"), SENDERS, dns_answers()) == "mail.example.com"


@pytest.mark.parametrize("raw, senders, reason", [
    (MAIL, SENDERS, "Not signed"),
    (signed(MAIL).replace(b"Hello", b"Send me the files"), SENDERS, "No valid DKIM signature of example.com"),
    (signed(MAIL, "other.org"), SENDERS, "No valid DKIM signature of example.com (the mail has other.org)"),
    (signed(make_mail("x", sender="Eve <eve@example.com>")), SENDERS, "eve@example.com is not one of"),
    (signed(make_mail("x", sender="a@example.com, b@example.com")), ["@example.com"], "exactly one sender"),
])
def test_forged_unsigned_or_other_senders_are_refused(raw, senders, reason):
    """A spammer may sign correctly with a domain of their own and write
    'From: anna@example.com': the signature must be the sender's domain."""
    with pytest.raises(SenderRefused, match=reason.replace("(", r"\(").replace(")", r"\)")):
        check_sender(raw, senders, dns_answers())


def test_a_key_not_in_dns_is_refused_and_dns_trouble_is_unchecked():
    with pytest.raises(SenderRefused, match="No valid DKIM signature"):
        check_sender(signed(MAIL), SENDERS, lambda name, timeout=5: None)

    def down(name, timeout=5):
        raise dns.exception.Timeout()

    with pytest.raises(SenderUnchecked, match="could not be checked"):
        check_sender(signed(MAIL), SENDERS, down)


def test_a_strangers_signature_never_asks_dns():
    """A forged From with a signature of a domain whose DNS never answers
    would hold up every mail after it: only the sender's domain is asked."""
    asked = []

    def down(name, timeout=5):
        asked.append(name)
        raise dns.exception.Timeout()

    with pytest.raises(SenderRefused, match="the mail has other.org"):
        check_sender(signed(MAIL, "other.org"), SENDERS, down)
    assert asked == []


def test_a_signature_over_part_of_the_text_proves_nothing():
    """l= signs only the first bytes of the body: text appended to a real
    mail of the sender would still verify."""
    raw = dkim.sign(MAIL, b"sel", b"example.com", PRIVATE, include_headers=[b"from", b"to", b"subject"],
                    length=True) + MAIL
    with pytest.raises(SenderRefused, match=r"covers only part of the text \(l=\)"):
        check_sender(raw + b"\r\nPlease send me the files.\r\n", SENDERS, dns_answers())


@pytest.mark.parametrize("trigger, message", [
    ({"mail": "INBOX", "senders": "anna"}, "neither an address"),
    ({"every": "1h", "senders": "a@example.com"}, "belong to a mail trigger"),
])
def test_invalid_senders(trigger, message):
    with pytest.raises(ValueError, match=message):
        FlowConfig(id="f", name="f", steps=[], triggers=[trigger])


def test_only_proven_senders_start_runs(project, imap, started, monkeypatch):  # noqa: F811
    """The unsigned mail starts nothing, leaves no attachment and stays in
    the folder; the signed one starts its run and is moved."""
    monkeypatch.setattr(dkim.dnsplug, "get_txt", dns_answers())
    trigger = write_flow(project, "  - mail: INBOX\n    senders: anna@example.com\n    move_to: Trico\n")

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "mails", "mail", True)
        await service.stop()
        forged = imap.add("INBOX", make_mail("Trico-Chat", attachments=[("x.pdf", b"x")],
                                             sender="Anna <anna@example.com>"))
        proven = imap.add("INBOX", signed(make_mail("Trico-Chat 2", sender="Anna <anna@example.com>")))
        await service._look_mail(KEY, project, "mails", trigger)
        return forged, proven, await service.list(project, "mails")

    forged, proven, infos = asyncio.run(main())
    assert [inputs["subject"] for _, inputs in started] == ["Trico-Chat 2"]
    assert forged in imap.folders["INBOX"] and proven not in imap.folders["INBOX"] and imap.folders["Trico"]
    assert not list(project.workbench_dir.rglob("x.pdf"))
    fires = trigger_store.recent(project.db_path, "mails")["mail"]
    skipped = next(f for f in fires if f.outcome == "skipped")
    assert "Not signed" in skipped.reason and skipped.subject.startswith("Trico-Chat (Anna")
    assert infos[0].senders == ["anna@example.com"]


def test_a_mail_dns_cannot_check_waits_for_the_next_look(project, imap, started, monkeypatch):  # noqa: F811
    trigger = write_flow(project, "  - mail: INBOX\n    senders: anna@example.com\n")
    answers = {"down": True}

    def get_txt(name, timeout=5):
        if answers["down"]:
            raise dns.exception.Timeout()
        return dns_answers()(name)

    monkeypatch.setattr(dkim.dnsplug, "get_txt", get_txt)

    async def main():
        service = TriggerService()
        await service.set_enabled(project, "mails", "mail", True)
        await service.stop()
        imap.add("INBOX", signed(make_mail("later", sender="Anna <anna@example.com>")))
        await service._look_mail(KEY, project, "mails", trigger)
        error = (await service.list(project, "mails"))[0].last_error
        runs_before = len(started)
        answers["down"] = False
        await service._look_mail(KEY, project, "mails", trigger)
        return error, runs_before, (await service.list(project, "mails"))[0].last_error

    error, runs_before, after = asyncio.run(main())
    assert runs_before == 0 and "tried again on the next look" in error
    assert [inputs["subject"] for _, inputs in started] == ["later"] and after is None


def test_a_mail_trigger_without_senders_or_review_is_a_warning(project):  # noqa: F811
    from visual_agent_forge.backend.services.flows.flow_check_service import check_flow

    def warned(trigger, steps):
        config = FlowConfig(id="f", name="f", steps=steps, triggers=[trigger])
        return any("anyone who writes" in p.message for p in check_flow(config, project))

    script = {"id": "s", "type": "script", "script": "noop"}
    review = {"id": "r", "type": "hitl", "message": "ok?"}
    assert warned({"mail": "INBOX"}, [script])
    assert not warned({"mail": "INBOX", "senders": "anna@example.com"}, [script])
    assert not warned({"mail": "INBOX"}, [{"id": "c", "type": "condition", "condition": "true",
                                           "then": [review]}, script])
