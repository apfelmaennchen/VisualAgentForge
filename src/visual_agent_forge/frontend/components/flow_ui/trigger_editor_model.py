"""
Visual Agent Forge - Trigger Editor Model
=========================================
UI-free logic of the trigger cards in the flow editor: which fields a
trigger kind has, a template for a new trigger, the id the backend gives an
unnamed one, a plain-language preview ("Mon–Fri at 08:00"), and what the
inputs of its runs may refer to. The cards edit the `triggers:` list of the
flow file through the same FrontmatterDocument as the step cards.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from visual_agent_forge.schemas.flows import MAIL_INPUTS, RUN_END_STATUSES, TRIGGER_KINDS

KIND_ICON = {
    "schedule": "event", "every": "update", "folder": "folder_open", "mail": "mail",
    "watch": "visibility", "webhook": "webhook", "after": "redo", "knowledge": "menu_book",
}
KIND_LABEL = {
    "schedule": "Schedule", "every": "Interval", "folder": "Folder", "mail": "Mail",
    "watch": "Watch a tool", "webhook": "Webhook", "after": "After another flow",
    "knowledge": "Knowledge document",
}
# Ready-made schedules for the cron field's menu (label, expression)
CRON_PRESETS = [
    ("Every day at 07:00", "0 7 * * *"),
    ("Mon–Fri at 08:00", "0 8 * * 1-5"),
    ("Mondays at 07:00", "0 7 * * 1"),
    ("Every hour", "0 * * * *"),
    ("Every 15 minutes", "*/15 * * * *"),
    ("1st of the month at 06:00", "0 6 1 * *"),
]
STATUS_OPTIONS = list(RUN_END_STATUSES) + ["any"]


@dataclass(frozen=True)
class TriggerField:
    """One field of a trigger card. `key` is the path below the trigger
    (('watch', 'tool')); widget: text, bool, select, list (comma-separated:
    one value or a list), statuses (multi select), json."""

    key: tuple[str, ...]
    label: str
    widget: str = "text"
    source: Any = None  # select: static options or 'tools', 'flows', 'knowledge', 'inputs'
    hint: str = ""


_SESSION = TriggerField(("session",), "Shared session", hint="All runs of this trigger share this session (they "
                        "see each other's results with session history). Empty: a new session per run.")
_CATCH_UP = TriggerField(("catch_up",), "Missed runs", "select", ["last", "none"],
                         "Runs missed while VAF was not running: 'last' starts the latest one when VAF starts "
                         "again, 'none' skips them.")

FIELDS: dict[str, list[TriggerField]] = {
    "schedule": [
        TriggerField(("schedule",), "Cron (minute hour day month weekday)",
                     hint="5 fields in this computer's time zone, e.g. '0 7 * * 1-5' = Mon–Fri at 7:00. "
                     "The menu next to it has common ones."),
        _CATCH_UP, _SESSION,
    ],
    "every": [
        TriggerField(("every",), "Every", hint="'15m', '2h', '1d' (at least '1m'), counted from when the "
                     "trigger was switched on."),
        _CATCH_UP, _SESSION,
    ],
    "folder": [
        TriggerField(("folder",), "Folder in .forge/inbox", hint="Relative to the project's inbox: 'scans' watches "
                     ".forge/inbox/scans (git ignores .forge), created when the trigger is switched on. Every "
                     "new file starts a run with a copy of it in the run's work folder."),
        TriggerField(("pattern",), "Only files like", "list", hint="e.g. '*.pdf' or '*.pdf, *.jpg'; empty: all."),
        TriggerField(("input",), "Input for the file name", "select", "inputs",
                     "The flow input that gets the file's name (default 'file')."),
        TriggerField(("move",), "Move the file", "bool", hint="Move it into the run's work folder instead of "
                     "copying it (the folder empties as files are processed)."),
        _SESSION,
    ],
    "mail": [
        TriggerField(("mail",), "Mail folder", hint="IMAP folder (the project's IMAP_* settings), e.g. 'INBOX' "
                     "or 'VAF/Invoices'. Its runs get " + ", ".join(MAIL_INPUTS) + " as far as the flow "
                     "declares them."),
        TriggerField(("search",), "Only mails matching", hint="IMAP search, e.g. FROM \"billing@acme.com\" "
                     "or SUBJECT \"Invoice\"."),
        TriggerField(("senders",), "Only from (DKIM)", "list", hint="Only these senders, e.g. 'you@example.com' "
                     "or '@example.com' (several: separated by commas), each proven by a valid DKIM signature of "
                     "its domain: a From line alone can be forged. Others start nothing and stay in the folder."),
        TriggerField(("poll",), "Look every", hint="'2m' (default), at least '1m'."),
        TriggerField(("move_to",), "Move to folder", hint="Move the mail there once its run started, "
                     "e.g. 'VAF/Done'."),
        TriggerField(("mark_read",), "Mark read", "bool", hint="Mark the mail read once its run started."),
        _SESSION,
    ],
    "watch": [
        TriggerField(("watch", "tool"), "Read-only tool", "select", "tools",
                     "Called every so often without a model; only tools that only read (and need no approval "
                     "for these arguments)."),
        TriggerField(("watch", "every"), "Every", hint="How often to call it: '15m' (default), at least '1m'."),
        TriggerField(("watch", "when"), "Start when", hint="A condition on the result, e.g. data.quantity < 10 "
                     "(for lists also item): starts once when it becomes true. Empty: when the result changes."),
        TriggerField(("watch", "items"), "One run per item of", hint="An expression giving a list, e.g. "
                     "data.entries: a run per new item."),
        TriggerField(("watch", "once_per"), "Same event if same", hint="e.g. item.id or data.version: one run "
                     "per value."),
        _SESSION,
    ],
    "webhook": [
        TriggerField(("webhook", "get"), "Also GET", "bool", hint="Also accept GET (links, bookmarklets); the "
                     "values are in query."),
        TriggerField(("webhook", "signature_header"), "Signature header", hint="A header with an HMAC-SHA256 "
                     "signature of the body, e.g. X-Hub-Signature-256 (empty: no check)."),
        TriggerField(("webhook", "signature_secret"), "Secret setting", hint="The project setting (.env) with "
                     "the signature's secret, e.g. GITHUB_WEBHOOK_SECRET."),
        TriggerField(("webhook", "once_per"), "Same event if same", hint="Senders retry: e.g. body.id or "
                     "headers['x-github-delivery'] starts one run per value."),
        TriggerField(("webhook", "example"), "Example body (JSON)", "json", hint="A sample request body: the "
                     "check fills the inputs with it and Fire now sends it."),
        _SESSION,
    ],
    "after": [
        TriggerField(("after",), "After flow", "select", "flows", "Starts this flow when a run of that flow "
                     "ends ('*': any other flow)."),
        TriggerField(("status",), "When it", "statuses", hint="Which ends count: completed (default), failed, "
                     "cancelled, or any."),
        TriggerField(("share_session",), "Same session", "bool", hint="Run in the finished run's session "
                     "(its files and history)."),
    ],
    "knowledge": [
        TriggerField(("knowledge",), "Knowledge folder", "select", "knowledge", "A run per new or changed "
                     "document once it is indexed ('.': the whole knowledge base; a rebuild starts nothing)."),
        TriggerField(("pattern",), "Only files like", "list", hint="e.g. '*.pdf'; empty: all."),
        _SESSION,
    ],
}

# What a trigger's input values may refer to ({{ … }}); kinds not listed
# take plain values
REFERENCES: dict[str, list[tuple[str, str]]] = {
    "watch": [("the tool's result", "{{ data }}"), ("the current item (with 'items')", "{{ item }}")],
    "webhook": [("the request body (JSON or form fields)", "{{ body }}"), ("URL parameters", "{{ query }}"),
                ("the body as text", "{{ text }}"), ("request headers", "{{ headers }}")],
    "after": [("its output", "{{ run.output }}"), ("its error", "{{ run.error }}"),
              ("its status", "{{ run.status }}"), ("its inputs", "{{ run.inputs }}"),
              ("its step results", "{{ run.results }}"), ("its flow", "{{ run.flow_id }}"),
              ("its run id", "{{ run.execution_id }}"), ("its session", "{{ run.session_id }}")],
    "knowledge": [("the document's path", "{{ file.path }}"), ("its name", "{{ file.name }}"),
                  ("its folder", "{{ file.folder }}"), ("its language", "{{ file.language }}"),
                  ("its number of chunks", "{{ file.chunks }}"), ("its size in bytes", "{{ file.size }}")],
}


def kind_of(trigger: Any) -> str | None:
    """The kind a trigger of the file has (the first kind key set), as the
    backend decides it."""
    if not isinstance(trigger, dict):
        return None
    for kind in TRIGGER_KINDS:
        value = trigger.get(kind)
        if value or (kind == "webhook" and value == {}):
            return kind
    return None


def effective_ids(triggers: Any) -> list[str]:
    """The id of each trigger: its own, or its kind numbered from the second
    of a kind on ('schedule', 'schedule_2'), like FlowConfig."""
    seen: dict[str, int] = {}
    ids = []
    for trigger in triggers if isinstance(triggers, list) else []:
        own = trigger.get("id") if isinstance(trigger, dict) else None
        if own:
            ids.append(str(own))
            continue
        kind = kind_of(trigger) or "trigger"
        seen[kind] = seen.get(kind, 0) + 1
        ids.append(kind if seen[kind] == 1 else f"{kind}_{seen[kind]}")
    return ids


def new_trigger(kind: str, other_flows: list[str] | None = None, read_only_tools: list[str] | None = None) -> dict[
        str, Any]:
    """A trigger of `kind` with sensible values to change. A watch gets a
    read-only tool right away: without one the file would not load until
    one is picked."""
    if kind == "schedule":
        return {"schedule": "0 8 * * 1-5"}
    if kind == "every":
        return {"every": "1h"}
    if kind == "folder":
        return {"folder": "scans", "pattern": "*.pdf"}
    if kind == "mail":
        return {"mail": "INBOX"}
    if kind == "watch":
        tools = read_only_tools or []
        tool = "generic_api_request" if "generic_api_request" in tools else (tools[0] if tools else "")
        return {"watch": {"tool": tool, "every": "15m"}}
    if kind == "webhook":
        return {"webhook": True}
    if kind == "after":
        return {"after": (other_flows or ["*"])[0]}
    if kind == "knowledge":
        return {"knowledge": "."}
    raise ValueError(f"Unknown trigger kind '{kind}'.")


def arg_value(type_words: str, raw: str) -> Any:
    """A watch tool's argument as typed into its field, in the type the
    tool takes ('integer', 'number', 'list of text', 'text', as the tool
    reference names them); '' is None (left out). A list is a list also for
    one value: the tool refuses a single text."""
    text = (raw or "").strip()
    if not text:
        return None
    if type_words.startswith("list"):
        return [part.strip() for part in text.split(",") if part.strip()]
    if type_words in ("integer", "number"):
        try:
            return int(text) if type_words == "integer" else float(text)
        except ValueError:
            return text  # the check says what is wrong
    return text


def list_value(raw: str) -> str | list[str] | None:
    """'*.pdf' -> '*.pdf', '*.pdf, *.jpg' -> ['*.pdf', '*.jpg'], '' -> None."""
    values = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if not values:
        return None
    return values[0] if len(values) == 1 else values


def list_text(value: Any) -> str:
    if value is None:
        return ""
    return ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)


def json_value(raw: str) -> Any:
    """The example body: JSON if it parses, else the text itself (a body
    need not be JSON); empty: None."""
    if not (raw or "").strip():
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def json_text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)


def body_references(example: Any, prefix: str = "body", depth: int = 2) -> list[tuple[str, str]]:
    """{{ body.<key> }} for the keys of a webhook's example body (two levels)."""
    found: list[tuple[str, str]] = []
    if isinstance(example, dict) and depth > 0:
        for key, value in example.items():
            if not re.fullmatch(r"[A-Za-z_]\w*", str(key)):
                continue
            path = f"{prefix}.{key}"
            found.append((f"from the example: {json.dumps(value, ensure_ascii=False, default=str)[:40]}",
                          f"{{{{ {path} }}}}"))
            found.extend(body_references(value, path, depth - 1))
    return found


# --- plain-language preview -----------------------------------------------

_DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
_DAY_NUMBERS = {name.lower(): number for number, name in enumerate(_DAY_NAMES)}


def _day(text: str) -> int | None:
    text = text.strip().lower()
    if text.isdigit() and 0 <= int(text) <= 7:
        return int(text) % 7
    return _DAY_NUMBERS.get(text[:3])


def _weekdays(field: str) -> str | None:
    """'1-5' -> 'Mon–Fri', '1' -> 'Mondays', '1,3,5' -> 'Mon, Wed, Fri'."""
    parts = []
    for part in field.split(","):
        if "-" in part:
            first, _, last = part.partition("-")
            a, b = _day(first), _day(last)
            if a is None or b is None:
                return None
            parts.append(f"{_DAY_NAMES[a]}–{_DAY_NAMES[b]}")
        else:
            day = _day(part)
            if day is None:
                return None
            parts.append(_DAY_NAMES[day])
    if len(parts) == 1 and "–" not in parts[0]:
        return {"Mon": "Mondays", "Tue": "Tuesdays", "Wed": "Wednesdays", "Thu": "Thursdays", "Fri": "Fridays",
                "Sat": "Saturdays", "Sun": "Sundays"}[parts[0]]
    return ", ".join(parts)


def cron_text(expression: str) -> str:
    """The common cron forms in words; others as they are."""
    fields = (expression or "").split()
    if len(fields) != 5:
        return f"cron '{expression}' (needs 5 fields)"
    minute, hour, dom, month, dow = fields
    step = re.fullmatch(r"\*/(\d+)", minute)
    if step and hour == "*" and dom == month == dow == "*":
        return f"every {step.group(1)} minutes"
    if not minute.isdigit():
        return f"cron '{expression}'"
    if hour == "*":
        when = f"every hour at :{int(minute):02d}"
    elif hour.isdigit():
        when = f"at {int(hour):02d}:{int(minute):02d}"
    elif re.fullmatch(r"\d+(,\d+)+", hour):
        when = "at " + ", ".join(f"{int(h):02d}:{int(minute):02d}" for h in hour.split(","))
    else:
        return f"cron '{expression}'"
    if month != "*":
        return f"cron '{expression}'"
    if dom == "*" and dow == "*":
        return f"every day {when}" if hour != "*" else when
    if dom == "*":
        days = _weekdays(dow)
        return f"{days} {when}" if days else f"cron '{expression}'"
    if dow == "*" and dom.isdigit():
        return f"on day {int(dom)} of every month {when}"
    return f"cron '{expression}'"


def preview(trigger: Any) -> str:
    """What the trigger does, in words, for the card's header."""
    kind = kind_of(trigger)
    if kind is None:
        return "no kind set"
    t = trigger
    patterns = list_text(t.get("pattern"))
    if kind == "schedule":
        return cron_text(str(t["schedule"]))
    if kind == "every":
        return f"every {t['every']} from when it is switched on"
    if kind == "folder":
        files = f"new {patterns} file" if patterns else "new file"
        return f"every {files} in .forge/inbox/{t['folder']}/" + (" (moved into the run)" if t.get("move") else "")
    if kind == "mail":
        text = f"every new mail in {t['mail']}" + (f" matching {t['search']}" if t.get("search") else "")
        if t.get("senders"):
            text += f" from {list_text(t['senders'])} (DKIM)"
        return text + (f", then moved to {t['move_to']}" if t.get("move_to") else "")
    if kind == "watch":
        watch = t["watch"] if isinstance(t["watch"], dict) else {}
        tool = watch.get("tool") or "(no tool yet)"
        if watch.get("items"):
            what = f"a run per new item of {watch['items']}"
        elif watch.get("when"):
            what = f"starts when {watch['when']}"
        else:
            what = "starts when its result changes"
        return f"calls {tool} every {watch.get('every') or '15m'}; {what}"
    if kind == "webhook":
        spec = t["webhook"] if isinstance(t["webhook"], dict) else {}
        text = "when its URL is called (" + ("GET or POST" if spec.get("get") else "POST") + ")"
        return text + (", signed" if spec.get("signature_header") else "")
    if kind == "after":
        other = "any other flow" if t["after"] == "*" else f"'{t['after']}'"
        statuses = list_text(t.get("status")) or "completed"
        return f"when a run of {other} ends ({statuses.replace(', ', ' or ')})"
    where = "the knowledge base" if str(t["knowledge"]).strip() in (".", "/") else f"knowledge/{t['knowledge']}"
    files = f"{patterns} document" if patterns else "document"
    return f"every new or changed {files} in {where}, once indexed"


def problems_for(index: int, trigger_id: str, local: list[str], server: list[Any]) -> list[tuple[str, str]]:
    """(severity, message) of trigger `index`: schema errors of the editor
    ('triggers.<index>…') and the backend check's ('triggers.<id>…')."""
    items = []
    for message in local:
        match = re.match(rf"triggers\.{index}(?:\.([^\s:]+))?:\s*(.*)", message, re.DOTALL)
        if match:
            items.append(("error", f"{match.group(1)}: {match.group(2)}" if match.group(1) else match.group(2)))
    for problem in server:
        field = problem.field or ""
        if field == f"triggers.{trigger_id}" or field.startswith(f"triggers.{trigger_id}."):
            items.append((problem.severity, problem.message))
    return items


def is_trigger_problem(message_or_field: str) -> bool:
    """Shown on a trigger card, not in the flow header."""
    return re.match(r"triggers\.", message_or_field or "") is not None
