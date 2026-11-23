"""
Visual Agent Forge - Mail Trigger
=================================
What a mail trigger sees: the new mails of an IMAP folder (the project's
IMAP_* settings, the connection of the imap tools), and what a run gets of
one: sender, subject, text and the attachments in its work folder.

New means a higher UID than the last one handled: IMAP numbers the mails of
a folder in ascending order, so "UIDVALIDITY:last UID" (the cursor) is all
a trigger has to remember, however large the mailbox. A changed UIDVALIDITY
means the folder was recreated and its numbers start over: the caller takes
a new baseline. Moving a mail into the folder by hand gives it a new UID, so
"move it to VAF/Invoices" starts a run.

Mails are read with BODY.PEEK: looking does not mark them read.

Call from worker threads (asyncio.to_thread): IMAP is blocking.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.forge.tools.library import imap_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flows import FlowTrigger

# Mails started per look; the rest come with the next one
MAX_PER_LOOK = 20
MAX_BODY_CHARS = 20_000
IMAP_SETTINGS = ("IMAP_SERVER", "IMAP_USER", "IMAP_PASSWORD")


@dataclass(frozen=True)
class Cursor:
    validity: str
    last_uid: int

    @classmethod
    def parse(cls, text: str | None) -> Cursor | None:
        match = re.fullmatch(r"(\w+):(\d+)", text or "")
        return cls(match.group(1), int(match.group(2))) if match else None

    def __str__(self) -> str:
        return f"{self.validity}:{self.last_uid}"


@dataclass
class Mail:
    uid: int
    sender: str = ""
    to: str = ""
    subject: str = ""
    date: str = ""
    body: str = ""
    attachments: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def label(self) -> str:
        """For the trigger log: 'Invoice 4711 (Anna <anna@example.com>)'."""
        text = f"{self.subject or '(no subject)'} ({self.sender})" if self.sender else self.subject
        return text[:150]

    def values(self, folder: str) -> dict[str, Any]:
        """The run's inputs (see schemas.flows.MAIL_INPUTS)."""
        return {
            "email_id": str(self.uid), "mail_folder": folder, "sender": self.sender, "to": self.to,
            "subject": self.subject, "date": self.date, "body": self.body,
            "attachments": [path.name for path in self.attachments],
        }


def missing_settings(project: ProjectContext) -> list[str]:
    return [name for name in IMAP_SETTINGS if not project.get_env(name)]


def _status(imap: Any, folder: str) -> Cursor:
    status, data = imap.status(imap_tool.encode_folder(folder), "(UIDNEXT UIDVALIDITY)")
    if status != "OK":
        raise ValueError(f"Mail folder '{folder}' could not be opened. Check its name (imap_list_folders).")
    text = b" ".join(d for d in data or [] if isinstance(d, bytes)).decode(errors="replace")
    validity = re.search(r"UIDVALIDITY (\d+)", text)
    uidnext = re.search(r"UIDNEXT (\d+)", text)
    if not validity or not uidnext:
        raise RuntimeError(f"The mail server did not report UIDVALIDITY/UIDNEXT for '{folder}': {text}")
    return Cursor(validity.group(1), int(uidnext.group(1)) - 1)


def baseline(project: ProjectContext, trigger: FlowTrigger) -> Cursor:
    """Where a switched-on trigger starts: the mails there now are not new."""
    with imap_tool.imap_connection(project) as imap:
        return _status(imap, trigger.mail or "INBOX")


def _search(imap: Any, criteria: str) -> list[int]:
    try:
        criteria.encode("ascii")
        status, data = imap.uid("SEARCH", None, criteria)
    except UnicodeEncodeError:
        status, data = imap.uid("SEARCH", "CHARSET", "UTF-8", criteria.encode("utf-8"))
    imap_tool._ok(status, data, f"Search '{criteria}'")
    return sorted(int(uid) for uid in (data[0] or b"").split()) if data else []


def _validity(imap: Any, folder: str) -> str:
    _, data = imap.response("UIDVALIDITY")
    values = [d for d in data or [] if d]
    if values:
        value = values[-1]
        return (value.decode() if isinstance(value, bytes) else str(value)).strip()
    return _status(imap, folder).validity


def look(project: ProjectContext, trigger: FlowTrigger, cursor: Cursor) -> tuple[str, list[int]]:
    """The folder's UIDVALIDITY and the UIDs of new matching mails, oldest
    first, at most MAX_PER_LOOK. A different UIDVALIDITY than the
    cursor's: no UIDs (the caller starts over)."""
    folder = trigger.mail or "INBOX"
    with imap_tool.imap_connection(project) as imap:
        imap_tool._select(imap, folder, readonly=True)
        validity = _validity(imap, folder)
        if validity != cursor.validity:
            return validity, []
        criteria = imap_tool.clean_criteria(trigger.search or "ALL")
        scope = f"UID {cursor.last_uid + 1}:*"
        uids = _search(imap, scope if criteria.upper() == "ALL" else f"{scope} {criteria}")
    # 'n:*' always includes the highest UID, even below n
    return validity, [uid for uid in uids if uid > cursor.last_uid][:MAX_PER_LOOK]


def newest(project: ProjectContext, trigger: FlowTrigger) -> int | None:
    """For a test fire: the newest mail matching the search, handled or not."""
    folder = trigger.mail or "INBOX"
    with imap_tool.imap_connection(project) as imap:
        imap_tool._select(imap, folder, readonly=True)
        uids = _search(imap, imap_tool.clean_criteria(trigger.search or "ALL"))
    return uids[-1] if uids else None


def fetch(project: ProjectContext, trigger: FlowTrigger, uid: int, destination: Path) -> Mail:
    """The mail with its attachments saved into `destination` (the run's
    work folder)."""
    folder = trigger.mail or "INBOX"
    with imap_tool.imap_connection(project) as imap:
        imap_tool._select(imap, folder, readonly=True)
        message = imap_tool.fetch_message(imap, str(uid).encode(), folder)
    body = imap_tool._text_body(message)
    if len(body) > MAX_BODY_CHARS:
        body = body[:MAX_BODY_CHARS] + "\n... [text shortened]"
    attachments, skipped = imap_tool.save_attachments(message, destination)
    return Mail(
        uid=uid,
        sender=imap_tool.decode_mime_header(message.get("From")),
        to=imap_tool.decode_mime_header(message.get("To")),
        subject=imap_tool.decode_mime_header(message.get("Subject")),
        date=str(message.get("Date", "")),
        body=body,
        attachments=attachments,
        skipped=skipped,
    )


def after_start(project: ProjectContext, trigger: FlowTrigger, uid: int) -> None:
    """What the flow file says to do with a mail once its run started: mark
    it read, move it. Written by the flow's author, so no approval."""
    if not trigger.mark_read and not trigger.move_to:
        return
    folder = trigger.mail or "INBOX"
    target = str(uid).encode()
    with imap_tool.imap_connection(project) as imap:
        imap_tool._select(imap, folder, readonly=False)
        if trigger.mark_read:
            status, data = imap.uid("STORE", target, "+FLAGS.SILENT", r"(\Seen)")
            imap_tool._ok(status, data, "Marking the mail read")
        if trigger.move_to:
            imap_tool._move(imap, target, trigger.move_to, create=True)
