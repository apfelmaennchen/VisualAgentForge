"""
Visual Agent Forge - IMAP Email Tools
=====================================
Tools to list folders, read and search emails, download attachments,
create folders, move, flag and delete emails over IMAP.

- Emails are addressed by their IMAP **UID**, which stays the same when
  other messages are moved or deleted (sequence numbers would shift and
  let a later call hit the wrong email).
- IDs are validated: single numbers, never a range like "1:*". Move,
  delete and flag take a list of IDs (at most MAX_IDS) and act on them with
  one command and one approval; the result names what was not found.
- Folder names are quoted and encoded (modified UTF-7, RFC 3501), so
  names such as "Gelöschte Elemente" work and cannot break the command.
- Credentials come from the project configuration: IMAP_SERVER, IMAP_USER,
  IMAP_PASSWORD, optional IMAP_PORT and IMAP_USE_SSL (default true).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import base64
import email
import email.policy
import imaplib
import re
from collections.abc import Generator
from contextlib import contextmanager
from email.header import decode_header, make_header
from email.message import Message
from typing import Annotated, Any, Literal
from pathlib import Path

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    safe_filename,
    session_dir,
    unique_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_ATTACHMENT_MB = 15
MAX_MESSAGE_MB = 50
MAX_EMAILS = 50
MAX_IDS = 50  # per move/delete/flag call: a batch, not a mailbox
MAX_BODY_CHARS = 3_000
TIMEOUT_SECONDS = 30
TRASH_NAMES = {"trash", "papierkorb", "deleted", "deleted items", "deleted messages", "gelöschte elemente"}

_UID = re.compile(r"^\d+$")


# --- connection ---------------------------------------------------------------------


@contextmanager
def imap_connection(project: ProjectContext) -> Generator[imaplib.IMAP4, None, None]:
    """Authenticated IMAP connection, closed and logged out afterwards."""
    server = project.get_env("IMAP_SERVER")
    username = project.get_env("IMAP_USER")
    password = project.get_env("IMAP_PASSWORD")
    missing = [n for n, v in (("IMAP_SERVER", server), ("IMAP_USER", username), ("IMAP_PASSWORD", password)) if not v]
    if missing:
        raise ValueError(project.missing_env_message("IMAP", missing, "IMAP_"))

    use_ssl = (project.get_env("IMAP_USE_SSL", "true") or "true").lower() in ("true", "1", "yes")
    default_port = 993 if use_ssl else 143
    try:
        port = int(project.get_env("IMAP_PORT") or default_port)
    except ValueError:
        port = default_port

    imap_class = imaplib.IMAP4_SSL if use_ssl else imaplib.IMAP4
    imap = imap_class(server, port, timeout=TIMEOUT_SECONDS)
    try:
        imap.login(username, password)
        yield imap
    finally:
        for close in (imap.close, imap.logout):
            try:
                close()
            except Exception:
                pass  # e.g. close() without a selected folder


# --- encoding helpers -----------------------------------------------------------------


def encode_folder(name: str) -> str:
    """Folder name for an IMAP command: modified UTF-7, quoted."""
    encoded, buffer = [], []

    def flush() -> None:
        if buffer:
            raw = "".join(buffer).encode("utf-16-be")
            encoded.append("&" + base64.b64encode(raw).decode().rstrip("=").replace("/", ",") + "-")
            buffer.clear()

    for char in str(name):
        if 0x20 <= ord(char) <= 0x7E:
            flush()
            encoded.append("&-" if char == "&" else char)
        else:
            buffer.append(char)
    flush()
    quoted = "".join(encoded).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{quoted}"'


def decode_folder(name: str) -> str:
    """Modified UTF-7 folder name from the server -> readable text."""

    def replace(match: re.Match) -> str:
        chunk = match.group(1)
        if not chunk:
            return "&"
        data = chunk.replace(",", "/")
        data += "=" * (-len(data) % 4)
        try:
            return base64.b64decode(data).decode("utf-16-be")
        except Exception:
            return match.group(0)

    return re.sub(r"&([^-]*)-", replace, name)


def parse_list_line(raw_line: str) -> tuple[set[str], str]:
    """(flags, folder name) of a LIST response line, e.g.
    '(\\HasNoChildren \\Trash) "/" "Papierkorb"'."""
    match = re.match(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL|\S+)\s+(?P<name>.*)', raw_line.strip())
    if not match:
        return set(), decode_folder(raw_line.strip())
    name = match.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    flags = {flag.lower() for flag in match.group("flags").split()}
    return flags, decode_folder(name)


def decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return str(value)


def check_uid(email_id: str) -> bytes:
    """One UID as bytes; anything else (ranges, lists, '*') is refused."""
    value = str(email_id).strip()
    if not _UID.match(value):
        raise ValueError(f"Invalid email ID '{email_id}': use one ID as returned by imap_read_emails.")
    return value.encode()


def check_uids(email_ids: list[str] | str) -> list[bytes]:
    """A list of single UIDs, duplicates removed, order kept. A string may
    hold several IDs separated by commas or spaces; every one must be a
    single number (no ranges, no '*')."""
    values = re.split(r"[,\s]+", email_ids.strip()) if isinstance(email_ids, str) else list(email_ids or [])
    uids: list[bytes] = []
    for value in values:
        if str(value).strip() == "" and isinstance(email_ids, str):
            continue
        uid = check_uid(value)
        if uid not in uids:
            uids.append(uid)
    if not uids:
        raise ValueError("No email ID given: pass the IDs as returned by imap_read_emails.")
    if len(uids) > MAX_IDS:
        raise ValueError(f"{len(uids)} emails at once is too many; at most {MAX_IDS} per call.")
    return uids


def _uid_set(uids: list[bytes]) -> bytes:
    """An explicit IMAP UID set '4711,4712' (never a range)."""
    return b",".join(uids)


def _existing(imap: imaplib.IMAP4, uids: list[bytes]) -> tuple[list[bytes], list[str]]:
    """(UIDs present in the selected folder, IDs not found there)."""
    status, data = imap.uid("SEARCH", None, "UID " + _uid_set(uids).decode())
    _ok(status, data, "Looking up the emails")
    found = set((data[0] or b"").split()) if data else set()
    present = [uid for uid in uids if uid in found]
    return present, [uid.decode() for uid in uids if uid not in found]


def _summary(action: str, done: list[bytes], missing: list[str]) -> str:
    ids = ", ".join(uid.decode() for uid in done)
    text = f"{action} {len(done)} email{'s' if len(done) != 1 else ''}" + (f": {ids}." if done else ".")
    if missing:
        text += f" Not found: {', '.join(missing)}."
    return text


def clean_criteria(criteria: str) -> str:
    """Search criteria without line breaks (they would end the command)."""
    value = re.sub(r"[\r\n]+", " ", str(criteria or "ALL")).strip()
    return value or "ALL"


def _ok(status: str, data: object, action: str) -> None:
    if status != "OK":
        detail = data[0].decode(errors="replace") if isinstance(data, list) and data and isinstance(data[0], bytes) else data
        raise RuntimeError(f"{action} failed: {detail}")


def _select(imap: imaplib.IMAP4, folder: str, readonly: bool) -> None:
    status, data = imap.select(encode_folder(folder), readonly=readonly)
    if status != "OK":
        raise ValueError(f"Folder '{folder}' could not be opened. Use imap_list_folders to see the names.")


def _capabilities(imap: imaplib.IMAP4) -> set[str]:
    return {str(c).upper() for c in getattr(imap, "capabilities", ())}


def _list_folders(imap: imaplib.IMAP4) -> list[tuple[set[str], str]]:
    status, data = imap.list()
    _ok(status, data, "LIST")
    return [
        parse_list_line(line.decode("utf-8", errors="replace"))
        for line in data or []
        if isinstance(line, bytes)
    ]


def _text_body(message: Message) -> str:
    """Plain text of an email (text/plain preferred, else HTML without tags)."""
    html = ""
    for part in message.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if part.get_content_type() == "text/plain":
            return text.strip()
        if part.get_content_type() == "text/html" and not html:
            html = text
    without_tags = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    without_tags = re.sub(r"<[^>]+>", " ", without_tags)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", without_tags)).strip()


def fetch_message(imap: imaplib.IMAP4, uid: bytes, folder: str) -> Message:
    """One email of the selected folder, without marking it read;
    ValueError if it is gone or larger than MAX_MESSAGE_MB."""
    return email.message_from_bytes(fetch_raw(imap, uid, folder), policy=email.policy.compat32)


def fetch_raw(imap: imaplib.IMAP4, uid: bytes, folder: str) -> bytes:
    """The email's bytes as the server keeps them (a DKIM signature is
    checked on these), without marking it read."""
    email_id = uid.decode()
    status, data = imap.uid("FETCH", uid, "(RFC822.SIZE)")
    _ok(status, data, f"Email {email_id}")
    size_match = re.search(rb"RFC822\.SIZE (\d+)", data[0] if data and isinstance(data[0], bytes) else b"")
    if not size_match:
        raise ValueError(f"Email {email_id} not found in '{folder}'.")
    if int(size_match.group(1)) > MAX_MESSAGE_MB * 1024 * 1024:
        raise ValueError(f"Email {email_id} is larger than {MAX_MESSAGE_MB} MB.")
    status, data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
    _ok(status, data, f"Email {email_id}")
    raw = next((part[1] for part in data or [] if isinstance(part, tuple)), None)
    if raw is None:
        raise ValueError(f"Email {email_id} not found in '{folder}'.")
    return raw


def save_attachments(message: Message, target_dir: Path) -> tuple[list[Path], list[str]]:
    """Writes the email's attachments into `target_dir` (names made safe,
    existing files not overwritten); returns the files and what was skipped."""
    target_dir.mkdir(parents=True, exist_ok=True)
    saved, skipped = [], []
    for part in message.walk():
        if part.get_content_maintype() == "multipart":
            continue
        filename = part.get_filename()
        if not filename and "attachment" not in str(part.get("Content-Disposition", "")).lower():
            continue
        name = safe_filename(decode_mime_header(filename), "attachment.bin")
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        if len(payload) > MAX_ATTACHMENT_MB * 1024 * 1024:
            skipped.append(f"{name} (larger than {MAX_ATTACHMENT_MB} MB)")
            continue
        target = unique_path(target_dir, name)
        target.write_bytes(payload)
        saved.append(target)
    return saved, skipped


# --- tools --------------------------------------------------------------------------


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_list_folders",
    description=(
        "Lists the mail folders on the IMAP server. Only needed for folders other than "
        "INBOX or when another tool reports that a folder does not exist."
    ),
    data_note="{folders: [{name, special}]}, special e.g. 'Trash' or ''",
    read_only=True,
)
def imap_list_folders(_project: ProjectContext, _json_output: bool = False) -> str | dict[str, Any]:
    with imap_connection(_project) as imap:
        folders = _list_folders(imap)
    result = []
    for flags, name in folders:
        special = sorted(f[1:].capitalize() for f in flags & {"\\trash", "\\sent", "\\drafts", "\\junk", "\\archive"})
        result.append({"name": name, "special": ", ".join(special)})
    if _json_output:
        return {"folders": result}
    if not result:
        return "No folders found."
    return "Folders:\n" + "\n".join(f"- {f['name']}" + (f" ({f['special']})" if f["special"] else "") for f in result)


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_read_emails",
    external_content=True,
    description=(
        "DEFAULT tool for checking emails. Lists or searches emails in INBOX (or another "
        "folder), newest first: ID, date, sender, subject, attachment hint. With "
        "include_body=true it also returns the text of each email (shortened). Reading "
        "does not mark emails as seen."
    ),
    data_note="{emails: [{email_id, date, sender, to, subject, has_attachments, body}], matches}; body only with include_body",
    read_only=True,
)
def imap_read_emails(
    _project: ProjectContext,
    folder: Annotated[str, Field(default="INBOX", description="Folder to read, default INBOX")] = "INBOX",
    search_criteria: Annotated[
        str,
        Field(
            default="ALL",
            description='IMAP search, e.g. ALL, UNSEEN, FROM "anna@example.com", SUBJECT "invoice", SINCE 01-Sep-2026, UID 1234',
        ),
    ] = "ALL",
    limit: Annotated[int, Field(default=10, description=f"Maximum number of emails (1-{MAX_EMAILS})")] = 10,
    include_body: Annotated[
        bool, Field(default=False, description="Also return the text of each email")
    ] = False,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    criteria = clean_criteria(search_criteria)
    count = min(max(int(limit or 10), 1), MAX_EMAILS)
    with imap_connection(_project) as imap:
        _select(imap, folder, readonly=True)
        try:
            criteria.encode("ascii")
            status, data = imap.uid("SEARCH", None, criteria)
        except UnicodeEncodeError:
            status, data = imap.uid("SEARCH", "CHARSET", "UTF-8", criteria.encode("utf-8"))
        _ok(status, data, f"Search '{criteria}'")
        uids = (data[0] or b"").split() if data else []
        if not uids:
            return {"emails": [], "matches": 0} if _json_output else f"No emails matching '{criteria}' in '{folder}'."

        what = "(UID RFC822.SIZE BODYSTRUCTURE BODY.PEEK[])" if include_body else "(UID RFC822.SIZE BODYSTRUCTURE BODY.PEEK[HEADER])"
        entries, records = [], []
        for uid in reversed(uids[-count:]):
            status, fetched = imap.uid("FETCH", uid, what)
            if status != "OK":
                continue
            for part in fetched or []:
                if not isinstance(part, tuple):
                    continue
                meta = part[0].decode(errors="replace").lower()
                message = email.message_from_bytes(part[1], policy=email.policy.compat32)
                has_attachment = "attachment" in meta or '("name"' in meta
                record = {
                    "email_id": uid.decode(), "date": message.get("Date", ""),
                    "sender": decode_mime_header(message.get("From")), "to": decode_mime_header(message.get("To")),
                    "subject": decode_mime_header(message.get("Subject")), "has_attachments": has_attachment,
                }
                entry = (
                    f"ID: {uid.decode()}\n"
                    f"Date: {message.get('Date', 'unknown')}\n"
                    f"From: {decode_mime_header(message.get('From'))}\n"
                    f"To: {decode_mime_header(message.get('To'))}\n"
                    f"Subject: {decode_mime_header(message.get('Subject')) or '(no subject)'}"
                    + (" [has attachments]" if has_attachment else "")
                )
                if include_body:
                    body = _text_body(message)
                    if len(body) > MAX_BODY_CHARS:
                        body = body[:MAX_BODY_CHARS] + "\n... [text shortened]"
                    entry += f"\n\n{body or '(no text)'}"
                    record["body"] = body
                entries.append(entry)
                records.append(record)
    if _json_output:
        return {"emails": records, "matches": len(uids)}
    more = f"\n\n({len(uids)} emails match; showing the newest {count}.)" if len(uids) > count else ""
    return ("\n---\n".join(entries) or "No emails could be read.") + more


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_download_attachments",
    description=(
        "Saves the attachments of one email into the session's work folder and returns "
        "their file names for other tools (e.g. analyze_pdf_file). Existing files are not overwritten."
    ),
    data_note="{files: [file names for other tools], paths: [workbench/... paths], skipped: [...]}",
)
def imap_download_attachments(
    _project: ProjectContext,
    _session_id: str,
    email_id: Annotated[str, Field(description="Email ID as returned by imap_read_emails")],
    folder: Annotated[str, Field(default="INBOX", description="Folder of the email")] = "INBOX",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    uid = check_uid(email_id)
    target_dir = session_dir(_project, _session_id, create=True)
    with imap_connection(_project) as imap:
        _select(imap, folder, readonly=True)
        message = fetch_message(imap, uid, folder)
    targets, skipped = save_attachments(message, target_dir)
    saved = [display_path(_project, target) for target in targets]
    names = [target.name for target in targets]

    if _json_output:
        return {"files": names, "paths": saved, "skipped": skipped}
    if not saved and not skipped:
        return f"Email {email_id} has no attachments."
    lines = [f"Saved {len(saved)} attachment(s) from email {email_id}:"] + [f"- {p}" for p in saved]
    if skipped:
        lines += ["Skipped:"] + [f"- {s}" for s in skipped]
    return "\n".join(lines)


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_create_folder",
    data_note='text: created, or that it already exists',
    description="Creates a new mail folder on the IMAP server.",
)
def imap_create_folder(
    _project: ProjectContext,
    folder_name: Annotated[str, Field(description="Name of the new folder")],
) -> str:
    if not str(folder_name).strip():
        raise ValueError("Folder name is empty.")
    with imap_connection(_project) as imap:
        status, data = imap.create(encode_folder(folder_name.strip()))
        # A flow creates its folders on every run: one that is there is fine
        if status != "OK" and "exist" in str(data).lower():
            return f"Folder '{folder_name.strip()}' already exists."
        _ok(status, data, f"Creating folder '{folder_name}'")
    return f"Folder '{folder_name.strip()}' created."


def _missing_folder(data: object) -> bool:
    """The server's answer that the target folder does not exist: TRYCREATE
    (RFC 3501), or a plain message for servers that leave the code out."""
    text = data[0].decode(errors="replace") if isinstance(data, list) and data and isinstance(data[0], bytes) else str(data)
    return "TRYCREATE" in text.upper() or "NONEXISTENT" in text.upper() or "doesn't exist" in text.lower()


def _move(imap: imaplib.IMAP4, uid: bytes, target: str, create: bool = False) -> None:
    """Moves messages (one UID or an explicit UID set): MOVE if the server
    supports it, otherwise copy + delete flag + expunge of just these UIDs
    (UIDPLUS). `create`: a missing target folder is created and the move
    tried again (a mail trigger's move_to, which the flow's author named);
    an agent's move says the folder is missing instead (a typo would make a
    folder)."""
    capabilities = _capabilities(imap)
    command = "MOVE" if "MOVE" in capabilities else "COPY"
    status, data = imap.uid(command, uid, encode_folder(target))
    if status != "OK" and _missing_folder(data):
        if not create:
            raise RuntimeError(f"There is no folder '{target}': create it with imap_create_folder "
                               "(imap_list_folders shows the folders there are), then move again.")
        created, answer = imap.create(encode_folder(target))
        _ok(created, answer, f"Creating the folder '{target}'")
        status, data = imap.uid(command, uid, encode_folder(target))
    if command == "MOVE":
        _ok(status, data, f"Moving to '{target}'")
        return
    _ok(status, data, f"Copying to '{target}'")
    status, data = imap.uid("STORE", uid, "+FLAGS.SILENT", r"(\Deleted)")
    _ok(status, data, "Marking the original as deleted")
    if "UIDPLUS" in capabilities:
        imap.uid("EXPUNGE", uid)
    # Without UIDPLUS the original stays flagged as deleted; a plain EXPUNGE
    # would also remove other messages someone flagged in this folder.


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_move_email",
    data_note='text: which emails were moved and which were not found',
    description=(
        "Moves emails (a list of IDs, up to 50) from a source folder to a target folder "
        "in one go."
    ),
)
def imap_move_email(
    _project: ProjectContext,
    email_ids: Annotated[
        list[str] | str,
        Field(description="One or more email IDs as returned by imap_read_emails, e.g. [\"4711\", \"4712\"]"),
    ],
    target_folder: Annotated[str, Field(description="Folder to move the email to")],
    source_folder: Annotated[str, Field(default="INBOX", description="Folder the email is in")] = "INBOX",
) -> str:
    uids = check_uids(email_ids)
    with imap_connection(_project) as imap:
        _select(imap, source_folder, readonly=False)
        present, missing = _existing(imap, uids)
        if present:
            _move(imap, _uid_set(present), target_folder)
    return _summary(f"Moved from '{source_folder}' to '{target_folder}':", present, missing)


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_set_flags",
    data_note='text: which emails were flagged and which were not found',
    description=(
        "Adds or removes an IMAP flag (\\Seen, \\Answered, \\Flagged, \\Draft, \\Deleted) "
        "on emails (a list of IDs, up to 50). Setting \\Deleted needs a person's approval."
    ),
    approval_note="when it sets the \\Deleted flag",
    requires_approval=lambda args: str(args.get("flag", "")).lower() == "\\deleted"
    and str(args.get("action", "add")).lower() == "add",
)
def imap_set_flags(
    _project: ProjectContext,
    email_ids: Annotated[
        list[str] | str,
        Field(description="One or more email IDs as returned by imap_read_emails, e.g. [\"4711\", \"4712\"]"),
    ],
    flag: Annotated[
        Literal["\\Seen", "\\Answered", "\\Flagged", "\\Draft", "\\Deleted"],
        Field(description="The flag to add or remove"),
    ],
    action: Annotated[Literal["add", "remove"], Field(default="add", description="add or remove")] = "add",
    folder: Annotated[str, Field(default="INBOX", description="Folder of the email")] = "INBOX",
) -> str:
    uids = check_uids(email_ids)
    with imap_connection(_project) as imap:
        _select(imap, folder, readonly=False)
        present, missing = _existing(imap, uids)
        if present:
            operation = "+FLAGS.SILENT" if action == "add" else "-FLAGS.SILENT"
            status, data = imap.uid("STORE", _uid_set(present), operation, f"({flag})")
            _ok(status, data, f"Setting {flag}")
    verb = f"Flag {flag} added to" if action == "add" else f"Flag {flag} removed from"
    return _summary(verb, present, missing)


@ollama_tool(
    category=ToolCategory.MAIL,
    name="imap_delete_email",
    data_note='text: which emails were deleted and which were not found',
    description=(
        "Deletes emails (a list of IDs, up to 50): moves them to the trash folder if the "
        "server has one, otherwise marks them as deleted. A person approves each call "
        "(one approval for the whole list)."
    ),
    requires_approval=True,
)
def imap_delete_email(
    _project: ProjectContext,
    email_ids: Annotated[
        list[str] | str,
        Field(description="One or more email IDs as returned by imap_read_emails, e.g. [\"4711\", \"4712\"]"),
    ],
    folder: Annotated[str, Field(
        default="INBOX", description="Folder the emails are in now (not the trash: they are moved there)",
    )] = "INBOX",
) -> str:
    uids = check_uids(email_ids)
    with imap_connection(_project) as imap:
        folders = _list_folders(imap)
        # Special-use flag (RFC 6154) first, then well-known names
        trash = next((name for flags, name in folders if "\\trash" in flags), None) or next(
            (name for _, name in folders if name.lower().split("/")[-1].split(".")[-1] in TRASH_NAMES), None
        )
        _select(imap, folder, readonly=False)
        present, missing = _existing(imap, uids)
        if not present:
            return _summary("Deleted", present, missing)
        if trash and trash.lower() != folder.lower():
            _move(imap, _uid_set(present), trash)
            return _summary(f"Moved to '{trash}':", present, missing)
        status, data = imap.uid("STORE", _uid_set(present), "+FLAGS.SILENT", r"(\Deleted)")
        _ok(status, data, "Marking as deleted")
    return _summary(f"Marked as deleted in '{folder}':", present, missing)
