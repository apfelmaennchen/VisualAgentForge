"""
Visual Agent Forge - Flow Definition Schemas
=============================================
Data models for flow definitions (the YAML frontmatter of flows/*.md).
Shared by the backend (loader/executor) and the frontend (editor
validation); runtime state and stream events live in flow_runs.py.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator


class StepType(str, Enum):
    AGENT = "agent"
    SCRIPT = "script"
    CONDITION = "condition"
    LOOP = "loop"
    HITL = "hitl"
    FLOW = "flow"  # another flow as one step (sub-flow)
    TOOL = "tool"  # one tool call without a model, the inputs are its arguments
    DECISION = "decision"  # questions answered with probabilities (Ollama System One)


# Loop steps: what a failing iteration does (see FlowStep.on_error)
ON_ERROR_MODES = ("fail", "continue", "collect")


class FormFieldType(str, Enum):
    TEXT = "text"
    TEXTAREA = "textarea"
    NUMBER = "number"
    BOOL = "bool"
    CHOICE = "choice"
    LIST = "list"  # one item per line (or a JSON array); value: list of strings
    # A choice shown as one button per option in a HITL form: the click is
    # the answer and sends the form, so there is no separate Submit
    BUTTONS = "buttons"
    # A file the person uploads or picks from the workbench; the run gets it
    # in its work folder and the value is its name there (flow_files.py)
    FILE = "file"


class FormField(BaseModel):
    """One field of a form: a human-in-the-loop step's form, or a flow's
    declared inputs (the start form)."""

    name: str = Field(..., description="Key of the value in the step result")
    type: FormFieldType = FormFieldType.TEXT
    label: str | None = Field(default=None, description="Shown above the field (default: name)")
    options: list[str] = Field(
        default_factory=list, description="Choices ('choice' and 'buttons' fields only)"
    )
    default: Any = Field(
        default=None,
        description="Pre-filled value; may be a template, e.g. '{{ steps.draft }}' "
        "to let the reviewer edit a draft",
    )
    required: bool = Field(
        default=True, description="Must be filled in ('bool' fields are never empty)"
    )
    description: str | None = Field(default=None, description="Help text shown with the field")

    @field_validator("options", mode="before")
    @classmethod
    def yaml_words(cls, value: Any) -> Any:
        """YAML reads `[yes, no]` as true and false and `[1, 2]` as numbers:
        options are meant as the words written (like a decision's criteria)."""
        if isinstance(value, list):
            return [("yes" if item is True else "no" if item is False else
                     str(item) if isinstance(item, (int, float)) else item) for item in value]
        return value

    @model_validator(mode="after")
    def validate_choice(self) -> FormField:
        if self.type in (FormFieldType.CHOICE, FormFieldType.BUTTONS) and not self.options:
            raise ValueError(f"{self.type.value.capitalize()} field '{self.name}' requires 'options'.")
        return self


DECISION_TYPES = ("choice", "yes_no", "score")
_QUESTION_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DecisionQuestion(BaseModel):
    """One question of a decision step. Its answer comes with probabilities,
    so a condition can also ask how sure it is."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["choice", "yes_no", "score"] = Field(
        ..., description="choice: one of the options · yes_no: the probability of yes · score: a place on a scale"
    )
    instructions: Any = Field(
        ..., description="The question (text, or JSON; templates allowed), e.g. 'Which team should handle it?'"
    )
    criteria: dict[str, str | None] | list[str] | None = Field(
        default=None,
        description="choice: the options, 2-26, as {key: description} (or a list of keys) · score: 2-26 "
        "descriptions from lowest to highest · yes_no: optional {yes: ..., no: ...} descriptions",
    )

    @field_validator("criteria", mode="before")
    @classmethod
    def yaml_yes_no(cls, value: Any) -> Any:
        """YAML reads the keys `yes:` and `no:` as true and false: they are
        meant as the words (yes_no descriptions, or options so named)."""
        if isinstance(value, dict):
            return {("yes" if key is True else "no" if key is False else key): item for key, item in value.items()}
        return value

    @model_validator(mode="after")
    def valid_criteria(self) -> DecisionQuestion:
        if self.instructions is None or (isinstance(self.instructions, str) and not self.instructions.strip()):
            raise ValueError("instructions: ask the question.")
        if self.type == "choice":
            options: dict[str, str | None] = self.criteria if isinstance(self.criteria, dict) else {
                str(key): None for key in self.criteria or []}
            if not 2 <= len(options) <= 26:
                raise ValueError("choice: give 2-26 options in 'criteria'.")
            self.criteria = options
        elif self.type == "score":
            if not isinstance(self.criteria, list) or not 2 <= len(self.criteria) <= 26:
                raise ValueError("score: give 2-26 descriptions in 'criteria', from lowest to highest.")
        elif self.criteria is not None:
            if not isinstance(self.criteria, dict) or set(self.criteria) - {"yes", "no"}:
                raise ValueError("yes_no: 'criteria' may only describe 'yes' and 'no'.")
        return self


class FlowStep(BaseModel):
    # A field no step has (a typo, an agent's option written on the step)
    # is an error, not a silent no-op: `think: false` on an agent step
    # passed the check and changed nothing
    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        ..., description="Unique identifier for the step within the flow DAG"
    )
    name: str | None = Field(
        default=None,
        description="Optional display label for UI logging (e.g. 'Extract Project Metadata')",
    )
    type: StepType = Field(
        ..., description="Mandatory discriminator for step execution type"
    )

    # --- Agent Step Requirements ---
    agent_id: str | None = Field(
        default=None,
        description="Target AGENT.md profile ID (required for 'agent' steps)",
    )
    task_id: str | None = Field(
        default=None,
        description="Target TASK.md template ID (required for 'agent' steps)",
    )

    # --- Script Step Requirements ---
    script: str | None = Field(
        default=None,
        description="Identifier for external script or inline python block (required for 'script' steps)",
    )
    execution_mode: str = Field(
        default="auto",
        description="Script execution mode: 'auto', 'python' or 'cli'",
    )
    timeout: float | None = Field(
        default=None, description="Script timeout in seconds (default: service default)"
    )

    # --- Tool Step ---
    tool: str | None = Field(
        default=None,
        description="Tool steps: the tool to call (its name, e.g. 'knowledge_file_outline'); "
        "the inputs are its arguments",
    )
    approve: bool = Field(
        default=False,
        description="Tool steps: run a tool that needs a person's approval (sending or deleting "
        "mail, API calls other than GET). The call is written in the flow; put a review step "
        "before it so a person sees what will happen.",
    )

    # --- Decision Step ---
    state: Any | None = Field(
        default=None,
        description="Decision steps: what is decided about (text or JSON; templates allowed), "
        "e.g. '{{ inputs.body }}'",
    )
    questions: dict[str, DecisionQuestion] | None = Field(
        default=None,
        description="Decision steps: the questions by name; the result has one answer per name, "
        "e.g. {{ steps.triage.team.choice }}",
    )
    model: str | None = Field(
        default=None, description="Decision steps: the System One model (default: VAF_DECISION_MODEL)"
    )

    # --- Control Flow Requirements (Condition / Loop) ---
    condition: str | None = Field(
        default=None,
        validation_alias=AliasChoices("condition", "condition_expr"),
        description="Condition steps: expression on earlier results, e.g. "
        "\"steps.classify.category == 'invoice'\" ({{ }} optional)",
    )
    then_steps: list[FlowStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("then", "then_steps"),
        description="Condition steps: executed if the condition is true (YAML key 'then')",
    )
    else_steps: list[FlowStep] | None = Field(
        default=None,
        validation_alias=AliasChoices("else", "else_steps"),
        description="Condition steps: executed if the condition is false (YAML key 'else')",
    )

    # --- Human-in-the-loop ---
    message: str | None = Field(
        default=None,
        description="HITL steps: text shown to the reviewer (template)",
    )
    show: Any | None = Field(
        default=None,
        description="HITL steps: what to review, e.g. '{{ steps.draft }}'",
    )
    form: list[FormField] | None = Field(
        default=None,
        description="HITL steps: fields the reviewer fills in; the step result is "
        "a dict of their values (no form = just 'Continue')",
    )

    # Loop Target Expressions & Aliases
    loop_over: Any | None = Field(
        default=None,
        description="Iterable expression or list from state context (required for 'loop' steps)",
    )
    over: Any | None = Field(default=None, description="Alias for loop_over")
    items: Any | None = Field(default=None, description="Alias for loop_over")

    # Loop Execution Configurations
    item_var: str = Field(
        default="item",
        description="Variable name assigned to the current iteration item in context",
    )
    concurrency: int = Field(
        default=1,
        ge=1,
        description="Maximum concurrent loop iterations (1 = sequential, >1 = parallel)",
    )
    output_mode: str = Field(
        default="all",
        description="Aggregation strategy for loop step outputs: 'all' or 'last_only'",
    )
    steps: list[FlowStep] | None = Field(
        default=None, description="Nested steps executed per loop iteration"
    )
    flow_ref: str | None = Field(
        default=None,
        description="Flow steps: the flow to run (its id); loop steps: a flow run per "
        "iteration instead of nested 'steps'",
    )
    on_error: str = Field(
        default="fail",
        description="Loop steps: what a failing iteration does. 'fail' stops the loop and the "
        "run; 'continue' leaves the iteration out of the results; 'collect' puts "
        "{error, failed_step, item} in its place.",
    )

    # --- Session history ---
    session_history: bool | None = Field(
        default=None,
        description="Agent steps only: let the agent see the session's chat "
        "history (previous steps and runs in the same session). Overrides the "
        "flow's session_history; unset = use the flow setting.",
    )

    # --- Input Mapping & Storage ---
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Unified input parameters passed to node execution",
    )

    @field_validator("on_error")
    @classmethod
    def _on_error_on_loops(cls, value: str, info: Any) -> str:
        # A field error (not the step's): the flow check can leave the field
        # out and check the rest of the flow in the same round
        step = info.data.get("id", "?")
        if value not in ON_ERROR_MODES:
            raise ValueError(f"Step '{step}': on_error must be one of {', '.join(ON_ERROR_MODES)}.")
        if value != "fail" and info.data.get("type") not in (StepType.LOOP, None):
            raise ValueError(f"Step '{step}': on_error is only available for loop steps.")
        return value

    @model_validator(mode="before")
    @classmethod
    def consolidate_inputs_and_loop_aliases(cls, data: Any) -> Any:
        """
        Normalizes 'input_mapping' or 'task_inputs' into 'inputs'
        and consolidates 'over' / 'items' aliases into 'loop_over'.
        """
        if isinstance(data, dict):
            # 1. Normalize inputs
            unified_inputs = {}
            for key in ("task_inputs", "input_mapping", "inputs"):
                if key in data and isinstance(data[key], dict):
                    unified_inputs.update(data[key])
            data["inputs"] = unified_inputs

            # 2. Normalize loop iteration targets (over / items -> loop_over)
            if not data.get("loop_over"):
                if data.get("over"):
                    data["loop_over"] = data["over"]
                elif data.get("items"):
                    data["loop_over"] = data["items"]

        return data

    @model_validator(mode="after")
    def validate_step_type_contracts(self) -> FlowStep:
        """Enforces mandatory field contracts based on the step type."""
        if self.type == StepType.AGENT:
            missing = []
            if not self.agent_id:
                missing.append("agent_id")
            if not self.task_id:
                missing.append("task_id")
            if missing:
                raise ValueError(
                    f"Agent step '{self.id}' requires: {', '.join(missing)}."
                )

        elif self.type == StepType.SCRIPT:
            if not self.script:
                raise ValueError(f"Script step '{self.id}' requires 'script'.")

        elif self.type == StepType.CONDITION:
            if not self.condition:
                raise ValueError(f"Condition step '{self.id}' requires 'condition'.")
            if not self.then_steps and not self.else_steps:
                raise ValueError(
                    f"Condition step '{self.id}' requires 'then' and/or 'else' steps."
                )

        elif self.type == StepType.HITL:
            if not self.message:
                raise ValueError(f"HITL step '{self.id}' requires a 'message'.")
            names = [f.name for f in self.form or []]
            if len(names) != len(set(names)):
                raise ValueError(f"HITL step '{self.id}' has duplicate form field names.")
            if sum(f.type is FormFieldType.BUTTONS for f in self.form or []) > 1:
                raise ValueError(f"HITL step '{self.id}' has more than one 'buttons' field; "
                                 "one click answers the form.")

        elif self.type == StepType.TOOL:
            if not self.tool:
                raise ValueError(f"Tool step '{self.id}' requires 'tool' (the name of the tool to call).")

        elif self.type == StepType.DECISION:
            if self.state is None or (isinstance(self.state, str) and not self.state.strip()):
                raise ValueError(f"Decision step '{self.id}' requires 'state' (what is decided about).")
            if not self.questions:
                raise ValueError(f"Decision step '{self.id}' requires 'questions'.")
            wrong = [name for name in self.questions if not _QUESTION_NAME.match(name)]
            if wrong:
                raise ValueError(f"Decision step '{self.id}': question names like 'team' or 'urgent' "
                                 f"(letters, digits, _), not {', '.join(wrong)}.")

        elif self.type == StepType.FLOW:
            if not self.flow_ref:
                raise ValueError(f"Flow step '{self.id}' requires 'flow_ref' (the id of the flow to run).")

        elif self.type == StepType.LOOP:
            target = self.loop_over or self.over or self.items
            if target is None:
                raise ValueError(
                    f"Loop step '{self.id}' requires an iteration target ('loop_over', 'over', or 'items')."
                )
            if not self.steps and not self.flow_ref:
                raise ValueError(
                    f"Loop step '{self.id}' requires either nested 'steps' or a 'flow_ref'."
                )


        return self


EVERY_UNITS = {"m": 60, "min": 60, "h": 3600, "d": 86400}
_EVERY = re.compile(r"^\s*(\d+)\s*(m|min|h|d)\s*$")
_NAME = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
TRIGGER_KINDS = ("schedule", "every", "folder", "mail", "watch", "webhook", "after", "knowledge")
RUN_END_STATUSES = ("completed", "failed", "cancelled")
# What a mail trigger hands its runs; a flow with declared inputs gets the
# ones it declares
MAIL_INPUTS = ("email_id", "mail_folder", "sender", "to", "subject", "date", "body", "attachments")
# Where folder triggers watch: a folder of the project's inbox. Scans and
# transcripts are private and only pass through, and git ignores .forge;
# the folder is written relative to it, so it cannot point anywhere else
INBOX = ".forge/inbox"
# A mail trigger's senders: an address or '@domain'
_SENDER = re.compile(r"^([^@\s]+)?@[a-z0-9.-]+\.[a-z]{2,}$")


def input_name(text: str) -> str:
    """A name an input can have, from its words: 'EMail Adresse' ->
    'email_adresse', 'Größe' -> 'groesse' (steps write {{ inputs.<name> }})."""
    for umlaut, plain in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")):
        text = text.replace(umlaut, plain)
    name = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "value"
    return f"_{name}" if name[0].isdigit() else name


def every_seconds(text: str, field: str = "every") -> int:
    """'15m', '2h', '1d' in seconds; ValueError for anything else."""
    match = _EVERY.match(text or "")
    if not match:
        raise ValueError(f"{field}: '{text}' is not an interval like '15m', '2h' or '1d'.")
    seconds = int(match.group(1)) * EVERY_UNITS[match.group(2)]
    if seconds < 60:
        raise ValueError(f"{field}: the shortest interval is one minute ('1m').")
    return seconds


def folder_path(text: str) -> str:
    """A folder of the project's inbox, as 'scans' or 'scans/2026' (for
    .forge/inbox/scans); ValueError for absolute paths, '..' and names
    starting with '.' (hidden, or the inbox's own path written out)."""
    raw = str(text or "").strip().replace("\\", "/").strip("/")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if (not parts or re.match(r"^[A-Za-z]:", raw) or str(text).strip().startswith(("/", "\\", "~"))
            or any(part.startswith(".") for part in parts)):
        raise ValueError(f"folder: '{text}' must be a folder in the project's inbox ({INBOX}), written "
                         f"relative to it, e.g. 'scans' for {INBOX}/scans.")
    return "/".join(parts)


class WatchSpec(BaseModel):
    """What a watch trigger looks at: a read-only tool, called every
    `every`, and when its result starts a run."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(..., description="A read-only tool, e.g. generic_api_request, scrape_website, imap_read_emails")
    args: dict[str, Any] = Field(default_factory=dict, description="The tool's arguments, as in a tool step")
    every: str = Field(default="15m", description="How often to call it ('15m', at least '1m')")
    when: str | None = Field(
        default=None,
        description="A condition on the result ('data', for lists also 'item'), e.g. 'data.quantity < 10'; "
        "the flow starts when it becomes true. Without it: when the result changed (or a new item came)",
    )
    items: str | None = Field(
        default=None, description="An expression giving a list, e.g. 'data.entries': a run per new item"
    )
    once_per: str | None = Field(
        default=None,
        description="What makes an event the same one, e.g. 'item.id' or 'data.version': a run once per "
        "value (again only after 'when' was false for it)",
    )

    @model_validator(mode="after")
    def valid(self) -> WatchSpec:
        self.tool = self.tool.strip()
        if not self.tool:
            raise ValueError("watch.tool: name a read-only tool.")
        every_seconds(self.every, "watch.every")
        return self


class WebhookSpec(BaseModel):
    """How a webhook trigger receives: POST (and GET) on its secret URL."""

    model_config = ConfigDict(extra="forbid")

    get: bool = Field(
        default=False, description="Also accept GET (bookmarklets, simple links): the values are in 'query'"
    )
    signature_header: str | None = Field(
        default=None,
        description="A header with an HMAC-SHA256 signature of the body to check, e.g. 'X-Hub-Signature-256'",
    )
    signature_secret: str | None = Field(
        default=None, pattern=r"^[A-Z][A-Z0-9_]*$",
        description="The project setting (.env) holding the signature's secret, e.g. 'GITHUB_WEBHOOK_SECRET'",
    )
    once_per: str | None = Field(
        default=None,
        description="What makes two deliveries the same event (senders retry), e.g. \"headers['x-github-delivery']\" "
        "or 'body.id': a run once per value",
    )
    example: Any = Field(
        default=None, description="A sample body: the check fills the inputs with it, Fire now sends it"
    )

    @model_validator(mode="after")
    def signature_pair(self) -> WebhookSpec:
        if bool(self.signature_header) != bool(self.signature_secret):
            raise ValueError("webhook: signature_header and signature_secret go together.")
        return self


class FlowTrigger(BaseModel):
    """Something that starts the flow without a person clicking Run. Off
    until switched on in the Flows view; the switch is not in the file, so
    a flow copied or pulled from git never starts by surprise."""

    model_config = ConfigDict(extra="forbid")  # a typo is an error, not a silent no-op

    id: str | None = Field(
        default=None, pattern=_NAME,
        description="Name of the trigger within the flow; default: its kind ('schedule', 'every'), "
        "numbered when there are several",
    )
    schedule: str | None = Field(
        default=None,
        description="Cron expression, 5 fields (minute hour day month weekday) in this computer's "
        "time zone, e.g. '0 7 * * 1' = Mondays at 7:00",
    )
    every: str | None = Field(
        default=None,
        description="Interval instead of a schedule: '15m', '2h', '1d' (at least one minute), "
        "counted from when the trigger was switched on",
    )
    folder: str | None = Field(
        default=None,
        description=f"A folder of the project's inbox to watch, relative to {INBOX}: 'scans' watches "
        f"{INBOX}/scans (git ignores .forge): "
        "every new file starts a run with a copy of it in the run's work folder",
    )
    pattern: str | list[str] | None = Field(
        default=None,
        description="Folder, knowledge: only files matching these names, e.g. '*.pdf' or ['*.pdf', '*.jpg']",
    )
    input: str = Field(
        default="file", description="Folder: the flow input that gets the file name (default 'file')"
    )
    move: bool = Field(
        default=False,
        description="Folder: move the file into the run's work folder instead of copying it "
        "(the folder empties as files are processed)",
    )
    mail: str | None = Field(
        default=None,
        description="A mail folder (IMAP, the project's .env), e.g. 'INBOX' or 'VAF/Invoices': every new "
        "mail starts a run with its sender, subject, text and attachments",
    )
    search: str | None = Field(
        default=None, description="Mail: only mails matching this IMAP search, e.g. 'FROM \"billing@acme.com\"'"
    )
    poll: str = Field(default="2m", description="Mail: how often to look ('2m', at least '1m')")
    move_to: str | None = Field(
        default=None, description="Mail: move the mail into this folder once its run started, e.g. 'VAF/Done'"
    )
    mark_read: bool = Field(default=False, description="Mail: mark the mail read once its run started")
    senders: str | list[str] | None = Field(
        default=None,
        description="Mail: only mails from these addresses ('you@example.com') or domains ('@example.com'), "
        "and only with a valid DKIM signature of the sender's domain: a From line alone can be forged",
    )
    watch: WatchSpec | None = Field(
        default=None, description="Calls a read-only tool every so often and starts the flow on what it finds"
    )
    knowledge: str | None = Field(
        default=None,
        description="A folder of the knowledge base ('.' for all): a run per document once it is indexed "
        "(new or changed; a rebuild of the index starts nothing)",
    )
    after: str | None = Field(
        default=None, pattern=r"^(\*|[A-Za-z0-9][A-Za-z0-9_.-]*)$",
        description="Another flow of the project ('*': any other): starts this one when a run of it ends",
    )
    status: str | list[str] | None = Field(
        default=None,
        description="After: which ends count, 'completed' (default), 'failed', 'cancelled', 'any', or a list",
    )
    share_session: bool = Field(
        default=False, description="After: run in the finished run's session (its files and history)"
    )
    webhook: WebhookSpec | None = Field(
        default=None, description="Starts the flow when its secret URL is called (true, or the options)"
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Flow inputs of the runs it starts (checked like the start form); for a watch "
        "trigger templates on its result ('{{ data.id }}', '{{ item.title }}'), for a webhook on the "
        "request ('{{ body.order.id }}', '{{ query.url }}')",
    )

    @field_validator("webhook", mode="before")
    @classmethod
    def webhook_true(cls, value: Any) -> Any:
        """`webhook: true` is a webhook with the defaults (false: none)."""
        if value is True:
            return {}
        return None if value is False else value
    session: str | None = Field(
        default=None, pattern=_NAME,
        description="Session all its runs share (they see each other with session_history); "
        "default: a new session per run",
    )
    catch_up: Literal["last", "none"] = Field(
        default="last",
        description="Runs missed while VAF was not running: 'last' starts the latest one when "
        "VAF starts again, 'none' skips them",
    )

    @model_validator(mode="after")
    def one_kind(self) -> FlowTrigger:
        kinds = [kind for kind in TRIGGER_KINDS if getattr(self, kind)]
        if len(kinds) != 1:
            raise ValueError(
                "A trigger needs exactly one of: schedule (cron, e.g. '0 7 * * 1'), every (e.g. '15m'), "
                "folder (e.g. 'scans' for .forge/inbox/scans), mail (e.g. 'INBOX'), watch (a tool and a condition), "
                "webhook (true), after (another flow's id) or knowledge (a folder of the knowledge base)."
            )
        if self.folder:
            self.folder = folder_path(self.folder)
        elif self.move or self.input != "file" or (self.pattern is not None and self.knowledge is None):
            raise ValueError("pattern, input and move belong to a folder trigger (pattern also to knowledge).")
        if self.knowledge is not None:
            self.knowledge = "." if self.knowledge.strip() in (".", "/") else folder_path(self.knowledge)
        if self.after:
            wrong = [s for s in self.statuses if s not in RUN_END_STATUSES]
            if wrong:
                raise ValueError(f"status: {', '.join(wrong)}; use completed, failed, cancelled or any.")
        elif self.status is not None or self.share_session:
            raise ValueError("status and share_session belong to an 'after' trigger.")
        if self.mail is not None:
            self.mail = self.mail.strip()
            if not self.mail or any(ch in self.mail for ch in "\r\n"):
                raise ValueError("mail: name a mail folder, e.g. 'INBOX'.")
            every_seconds(self.poll, "poll")
            if self.search and any(ch in self.search for ch in "\r\n"):
                raise ValueError("search: one line of IMAP search criteria.")
            for sender in self.sender_list:
                if not _SENDER.match(sender):
                    raise ValueError(f"senders: '{sender}' is neither an address ('you@example.com') nor a "
                                     "domain ('@example.com').")
        elif self.search is not None or self.poll != "2m" or self.move_to or self.mark_read or self.senders:
            raise ValueError("search, poll, move_to, mark_read and senders belong to a mail trigger.")
        if self.every:
            every_seconds(self.every)
        if self.schedule and len(self.schedule.split()) != 5:
            raise ValueError(
                f"schedule: '{self.schedule}' needs 5 fields (minute hour day month weekday), "
                "e.g. '0 7 * * 1'."
            )
        return self

    @property
    def sender_list(self) -> list[str]:
        """senders as a list, lower case (addresses and domains are)."""
        value = [self.senders] if isinstance(self.senders, str) else list(self.senders or [])
        return [s.strip().lower() for s in value if s and s.strip()]

    @property
    def kind(self) -> str:
        if self.schedule:
            return "schedule"
        if self.watch:
            return "watch"
        if self.webhook:
            return "webhook"
        if self.after:
            return "after"
        if self.knowledge:
            return "knowledge"
        return "every" if self.every else "folder" if self.folder else "mail"

    @property
    def spec(self) -> str:
        """As written: the cron expression, the interval or the folder."""
        if self.watch:
            return self.watch.tool
        if self.webhook:
            return "GET/POST" if self.webhook.get else "POST"
        if self.after:
            return self.after
        if self.knowledge:
            return self.knowledge
        return self.schedule or self.every or self.folder or self.mail or ""

    @property
    def statuses(self) -> list[str]:
        """After: the run ends that count."""
        values = [self.status] if isinstance(self.status, str) else list(self.status or ["completed"])
        return list(RUN_END_STATUSES) if "any" in values else values

    @property
    def patterns(self) -> list[str]:
        if self.pattern is None:
            return []
        return [self.pattern] if isinstance(self.pattern, str) else list(self.pattern)


class FlowConfig(BaseModel):
    # Keys the file has twice in one place (set by the loader; the check warns)
    _duplicate_keys: list[str] = PrivateAttr(default_factory=list)
    id: str
    name: str
    description: str | None = None
    inputs: list[FormField] = Field(
        default_factory=list,
        description="Declared flow inputs: the start form, checked at run start "
        "(types, required, defaults) and by the consistency check. Without "
        "declarations any inputs are accepted.",
    )
    session_history: bool = Field(
        default=False,
        description="If true, agent steps see the chat history of the session "
        "the flow runs in, including earlier runs in the same session. "
        "Default: every agent step runs isolated (only its task prompt).",
    )
    steps: list[FlowStep]
    output: str | None = Field(
        default=None,
        description="What the flow's result is: a top-level step id ('summarize') or an "
        "expression ('{{ steps.report.text }}'). Default: the result of the last top-level "
        "step that produced one, not counting review (hitl) steps.",
    )
    triggers: list[FlowTrigger] = Field(
        default_factory=list,
        description="What starts the flow on its own (a schedule, an interval); each is off until "
        "switched on in the Flows view",
    )
    inline_scripts: dict[str, str] = Field(
        default_factory=dict,
        description="Extracted Python scripts from the flow Markdown body",
    )
    documentation: str | None = Field(
        default="", description="Markdown body of the flow file (documentation)"
    )

    @model_validator(mode="after")
    def unique_input_names(self) -> FlowConfig:
        names = [field.name for field in self.inputs]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f"Flow inputs declared twice: {', '.join(duplicates)}.")
        # The start form has its own Start button
        buttons = [f.name for f in self.inputs if f.type is FormFieldType.BUTTONS]
        if buttons:
            raise ValueError(f"'buttons' is for review (hitl) forms; use 'choice' for the input(s) "
                             f"{', '.join(buttons)}.")
        return self

    @model_validator(mode="after")
    def trigger_ids(self) -> FlowConfig:
        """Unnamed triggers get their kind as id, numbered from the second
        of a kind on ('schedule', 'schedule_2')."""
        seen: dict[str, int] = {}
        ids: list[str] = []
        for trigger in self.triggers:
            if trigger.id is None:
                seen[trigger.kind] = seen.get(trigger.kind, 0) + 1
                count = seen[trigger.kind]
                trigger.id = trigger.kind if count == 1 else f"{trigger.kind}_{count}"
            ids.append(trigger.id)
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"Trigger ids used twice: {', '.join(duplicates)}; give each an 'id'.")
        return self


class FlowInfo(BaseModel):
    id: str
    name: str
    file_name: str
    file_path: str
    config: FlowConfig
    builtin: bool = Field(default=False, description="A flow that ships with VAF (Build a flow)")
    overridden: bool = Field(default=False, description="Built in, and the project has its own copy that "
                             "replaces it (deleting the copy brings the built-in one back)")


# --- Consistency check (see backend flow_check_service) ---


class FlowProblem(BaseModel):
    """A problem found before running a flow. Errors block a run (they would
    fail at runtime, usually after earlier steps already spent LLM time);
    warnings are hints."""

    severity: str = Field(..., description="'error' or 'warning'")
    message: str
    step_id: str | None = None
    step_path: list[int | str] = Field(
        default_factory=list,
        description="Index path of the step: [1, 0] = steps[1].steps[0] (loop "
        "body), [2, 'then', 0] = first step of the then branch of steps[2]; "
        "empty for flow-level problems",
    )
    field: str | None = Field(default=None, description="e.g. 'inputs.topic'")


def step_location(path: list[int | str]) -> str:
    """[1, 'then', 0] -> 'steps[1].then[0]', as the flow file nests it."""
    parts, key = [], "steps"
    for part in path:
        if isinstance(part, str):
            key = part
        else:
            parts.append(f"{key}[{part}]")
            key = "steps"
    return ".".join(parts)


def problems_text(problems: list[FlowProblem]) -> str:
    """The problems as lines of text: what the builder agent gets from
    check_flow_draft and what the chat's button sends it."""
    if not problems:
        return "No problems found."
    errors = sum(p.severity == "error" for p in problems)
    lines = [f"{errors} error(s), {len(problems) - errors} warning(s):"]
    for problem in problems:
        where = [f"step `{problem.step_id}`" if problem.step_id else "", step_location(problem.step_path),
                 problem.field or ""]
        place = ", ".join(w for w in where if w)
        lines.append(f"- {problem.severity}" + (f" ({place})" if place else "") + f": {problem.message}")
    return "\n".join(lines)


class FlowCheckRequest(BaseModel):
    text: str = Field(..., description="Complete flow file (may be unsaved)")
    flow_id: str | None = None
    inputs: dict[str, Any] | None = Field(
        default=None,
        description="Run inputs; when given, referenced flow inputs must be present",
    )
    whole: bool = Field(
        default=False,
        description="Also YAML and schema errors (the editor shows those itself) and "
        "a 'new_tasks' list counts as existing tasks",
    )
    new_tasks: list[str] = Field(default_factory=list, description="Task ids a draft brings along")
    task_files: list[str] = Field(
        default_factory=list,
        description="Task files a draft brings along: checked themselves and against the steps",
    )
    agent_files: list[str] = Field(default_factory=list, description="Agent files a draft brings along")


class FlowCheckResponse(BaseModel):
    problems: list[FlowProblem] = Field(default_factory=list)

    @property
    def errors(self) -> list[FlowProblem]:
        return [p for p in self.problems if p.severity == "error"]


# --- Form values (HITL answers and declared flow inputs) ---


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _to_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        text = str(value).strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        items = text.splitlines() if "\n" in text else text.split(",")
    return [item.strip() for item in items if item.strip()]


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def form_default_text(field_type: str, value: Any) -> Any:
    """A form field's default as the form shows it to the person: a list
    field one item per line, a text field a structured value as indented
    JSON (a review prefilled with a JSON text gets it back, rendered into
    a list, as JSON to edit); other fields and text unchanged. Never cut:
    what the person sends back unchanged is the whole value. The trial of
    *Build a flow* answers a review with the same text."""
    if value is None or isinstance(value, str):
        return value
    if field_type == "list" and isinstance(value, (list, tuple)):
        return "\n".join(str(item) for item in value)
    if field_type in ("list", "text", "textarea"):
        return json.dumps(value, indent=2, ensure_ascii=False, default=str)
    return value


def validate_form_values(
    fields: list[FormField] | list[dict[str, Any]],
    values: dict[str, Any] | None,
    use_defaults: bool = False,
) -> dict[str, Any]:
    """Checks and normalises values against form fields (types, required,
    choices); returns the normalised values or raises ValueError with a
    readable message. Unknown names are rejected, so typos (in an API call
    or a CLI --input) do not go unnoticed. With `use_defaults`, missing
    values take the field's default (flow inputs; a HITL form shows its
    defaults pre-filled instead)."""
    fields = [f if isinstance(f, FormField) else FormField.model_validate(f) for f in fields]
    values = dict(values or {})
    known = {f.name for f in fields}
    unknown = sorted(set(values) - known)
    if unknown:
        raise ValueError(
            f"Unknown field(s): {', '.join(unknown)}. Known: {', '.join(sorted(known)) or '-'}."
        )

    result: dict[str, Any] = {}
    for field in fields:
        label = field.label or field.name
        value = values.get(field.name)
        if _empty(value) and use_defaults and field.default is not None:
            value = field.default
        if field.type is FormFieldType.BOOL:
            result[field.name] = _to_bool(value)
            continue
        if value is None or _empty(value):
            if field.required:
                raise ValueError(f"'{label}' is required.")
            # An empty text is "" as an empty list is []: a step's
            # "{{ inputs.x }}" and a condition's `inputs.x | trim` see empty
            # text, not None (which became "None", a query OpenAlex was sent)
            result[field.name] = ([] if field.type is FormFieldType.LIST
                                  else "" if field.type in (FormFieldType.TEXT, FormFieldType.TEXTAREA)
                                  else None)
            continue
        if field.type is FormFieldType.NUMBER:
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"'{label}' must be a number.") from None
            result[field.name] = int(number) if number.is_integer() else number
        elif field.type in (FormFieldType.CHOICE, FormFieldType.BUTTONS):
            if str(value) not in field.options:
                raise ValueError(f"'{label}' must be one of: {', '.join(field.options)}.")
            result[field.name] = str(value)
        elif field.type is FormFieldType.LIST:
            items = _to_list(value)
            if not items and field.required:
                raise ValueError(f"'{label}' needs at least one item.")
            result[field.name] = items
        elif isinstance(value, (list, tuple)):
            # A list for a text field: one item per line, as a person types it
            # (str() would give "['a', 'b']", which a template reads back as a list)
            result[field.name] = "\n".join(str(item) for item in value)
        else:
            result[field.name] = value if isinstance(value, str) else str(value)
    return result
