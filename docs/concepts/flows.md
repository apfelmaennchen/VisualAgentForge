# Flows

**A flow is a repeatable process in a Markdown file: it fixes the order of
the work, agents think and act inside the steps, and people step in where
you want them to.**

![A flow run waiting at a review step](../img/flow-review.png)

```yaml
---
name: Research with review
inputs:
  - name: topic
    label: Topic
steps:
  - id: draft
    type: agent
    agent_id: vaf_default
    task_id: websearch_task
    inputs:
      topic: "{{ inputs.topic }}"
  - id: review
    type: hitl
    message: "Please review the research on **{{ inputs.topic }}**."
    show: "{{ steps.draft }}"
    form:
      - name: decision
        type: choice
        options: [approve, rework]
  - id: route
    type: condition
    condition: "steps.review.decision == 'approve'"
    then:
      - id: summarize
        type: agent
        agent_id: vaf_default
        task_id: summarize_task
        inputs:
          research_data: "{{ steps.draft }}"
---
Documentation of the flow (Markdown), and inline Python scripts.
```

## When to use a flow (and when a chat)

- **Flow:** the same work again and again, in a known order, with results
  you want to compare and trace: weekly reports, invoice processing,
  research briefs, anything you want to run from cron.
- **Chat:** exploring, one-off questions, work whose steps you don't know
  yet. A good chat often becomes a flow later.

## Walkthrough

1. **Flows › Run**, pick *Research with review*, fill in *Topic* in the start
   form and press ▶.
2. The *draft* card runs: you see the agent's thinking and tool calls live.
3. The run stops at *review*: read the draft, choose *approve* or *rework*,
   *Submit*.
4. *route* runs the `then` or the `else` branch depending on your answer.
5. Every run is kept: pick an earlier run in the *Run* selector, restart it
   from any top-level step, or run it again in the same session.

To change a flow, switch to **Edit**. Two editors show the same file, with
the file view in the inspector (all stay in sync, comments are kept); the
switch *Blocks | Cards* in the edit bar changes between them, unsaved
changes come along:

- **Blocks** (after Apple's Automator, a little Scratch): each step is a
  block with a title bar in the colour of its type (*Ask an agent*, *Use a
  tool*, *Repeat with each*, *If* …), what it is (agent and task, tool,
  condition …) as labelled rows, and two columns: **IN**, each input as
  *where it comes from → what the step calls it* (*sections › parts → parts*),
  and **OUT**, the result later steps use (→ *summary*) with its known
  fields. Every value is a pill, its colour says where it comes from (a
  legend above the blocks): green a flow input (*document*), blue the
  result of a step (*Split into sections › sections*, by the step's display name),
  yellow the item of a repeat (*section › text*), grey a fixed value; a
  condition is a line of code with pills in it. A
  click on a value opens it for editing, with every reference the step may
  use one click away; a click on an agent, task, tool or flow opens a
  searchable list. A repeat or an *If* holds its steps inside, with a bar
  on the left, up to *End of repeat* / *End if*; *Then* and *Else* mark the
  two branches. The **action library** on the right lists the steps and
  the tools a flow may call, searchable; drag an action onto the line
  between two blocks (also into a repeat or an *If*), or click it to add
  it at the blue line (click between two blocks to move that line).
  Each tool is an entry of its own, grouped by area (Mail, Spreadsheets,
  Documents …): tools are given by VAF. The areas fold away (the steps
  are open, the tool areas closed until you open one, with the number of
  entries beside them); a search opens every group it finds something in. A task is not in the library, it
  is what an agent does: *Ask an agent* first asks which task (or *New
  task …*), *Run another flow* which flow, so the block comes complete;
  cancelling adds nothing. Blocks are **moved with the mouse**: drag one
  by its title bar onto the line between two blocks, also into a repeat or
  an *If* and out again (the file's comments come along; the check then
  says if a reference no longer reaches). A new flow starts without steps
  and opens in the inspector as well. A click on a block's tool lists the tools by area with what
  each does, searchable by name and description.
  **Inputs are filled in**, as Automator passes one action's result on: a
  flow input of the same name, a field of the same name of what comes
  before, then the result of the step before (first in a repeat: its
  item); what is left becomes a declared flow input, so a new step has no
  open ends; a message says what each input got. That happens when a block
  is added and when its task, tool, flow or script is chosen in the block;
  a *Run a script* from the library gets an inline function of its own whose
  argument takes what comes before (the repeat's item by its name). A
  task in a sub-folder is listed as *folder › name* and set by its id
  (the file name), in both editors. A block inserted between
  two others **passes its result on**: where the next block took the
  previous result whole (`{{ steps.a }}`, or the repeat's item), it takes
  the new block's instead; a field of the old one (`steps.a.parts`) and a
  condition's code stay, and a review, an *If* or a *Decide* in between
  pass nothing on (their result is an answer, a branch, probabilities). The first block,
  **Flow input**, shows what a run asks for at the start, and as OUT the
  green pills later blocks take; ✎ there edits the inputs (name, type,
  default, add one), and *declare* adds the ones steps use but the flow
  does not declare. On every block, ✎ opens its details (id, display name,
  adding or removing inputs, form, questions, code) and ✕ deletes it.
- **Cards**: one card per step with every field.

Or edit the `.md` file in any editor — it's the same file.

**Beside the flow** the inspector shows the flow itself (its file: what it
does, its inputs), or the result of the run shown when it has one; a new,
empty flow opens the builder there. What you opened yourself (a task taken
over, the builder) stays.

## Writing flows with the assistant

Two ways, the same rules (built-in skill `flow_authoring`): a chat with the
agent `vaf_builder`, or the flow *Build a flow*, which drafts, checks, runs
a trial and corrects in fixed steps. What went wrong in real runs with
small models, and which model suits which role:
[Build a flow with small models](../plans/builder_journey.md).

### In the Workbench: `vaf_builder`

In the Workbench, pick the agent `vaf_builder` and describe the work ("read the newest invoice PDF, let me
check the amounts, then file it"), or, after doing the work once in a chat,
ask it to write that as a flow. It answers with the flow file (built-in
skill `flow_authoring`) and, if the flow needs one, the task file in a
block of its own. **→ Flow editor** under the answer opens the flow in
*Flows › Edit*: a new flow under its name, or the flow of the same name
with its content replaced. Nothing is saved until you click *Save*; the
check shows what is still wrong (an agent or task the project lacks, an
unknown tool argument), and *Revert* goes back to the saved file. **→ Task
inspector** next to it takes the task.

### The builder beside the editor

*Builder* in the edit bar opens the
flow *Build a flow* (below) in the inspector, next to the open flow; a
new flow (＋ beside the flow selector) opens it by itself.
Describe what the flow should do or what to change and click *Build*;
once the flow has steps, it goes along as it is in the editor (unsaved
changes too). The panel shows the rounds as they run (draft, each check
with its errors, each correction, with seconds and model), and at the end
the result with the design checklist. **Open the build run** shows the run
of *Build a flow* in a new browser tab: every step's card with what went
in and came out, the model's instructions and answers, the run record.
That tab changes nothing in this one (it remembers no view), so the
editor stays as it is; any run opens that way with
`/?flow=<flow id>&run=<run id>`. **Take over all** saves the
task and agent files (a changed one over the project's file, where it is;
the message names it, git keeps the old version) and puts the flow into the open editor, unsaved: its check then
finds them, *Revert* undoes the flow. A run starts the saved file, so
leaving the editor with unsaved changes (to *Run*, another flow) asks:
*Save*, *Discard* or *Keep editing*. **→ Flow editor**, **→ Task
inspector** and **→ Agent inspector** take one file each; the *Builder*
button brings the panel back with the last build. The result of a *Build a
flow* run in *Run* has the same buttons. Beside *Build a flow* itself the
builder makes a new flow and never puts its result into that file.

*Build a flow* and its tasks (`vaf_draft_flow`, `vaf_correct_flow`,
`vaf_review_flow`) are **built in**, like the agents `vaf_builder` and
Trico: every project has them, they improve with every update of VAF, and
the Flows view and the task inspector mark them *built-in*. They are
files you can read like any other (the flow in the editor, the tasks in
the task inspector). Saving one, e.g. with a question of your own in the
`DESIGN_CHECKLIST`, writes a **project copy** (`flows/vaf_build_flow.md`)
that replaces the built-in one in this project, marked *project copy*;
deleting the copy (*Reset to built-in*) brings the built-in one back. The
built-in one itself cannot be deleted. Projects from before this have
copies from the example pack: they count as project copies, reset them
to get the current version. Reopening the panel shows the flow's last build. The
chat with `vaf_builder` stays in the Workbench, for questions.

### The builder checks its own flows

Before it answers, `vaf_builder`
checks its draft with the tool `check_flow_draft`, the same check as the
editor's (plus YAML and schema errors), fixes what it reports and checks
again, at most three times (its skill `flow_authoring` says how; the calls
are in its steps). A task file its answer brings along is checked too,
and the step's inputs against it. When the same problems come back twice,
the tool tells it to stop and name them; when a correction has more errors
than the version before, to go back and change only what the first error
names (rewriting the whole flow broke what was right). The check names the closest known agent, task, tool, argument or
step for an unknown one (*Did you mean 'split_text'?*), in the editor too.
If the newest answer's flow (or its task file) still has errors, *Send the
problems to the agent* under it sends them as your message (in the chat,
as text you can read), and the agent fixes them. A task file whose YAML
does not load (often a `description` with `: ` in it, without quotes) is
still offered to the task inspector, and the check says what is wrong
instead of reporting the task missing.

### Build a flow

**Build a flow** (`vaf_build_flow`, built into VAF) does the same as a
flow, without relying on the model to call the check: a tool step
`flow_building_blocks` lists what the project has (its agents, its tasks
with their variables and answer fields, its flows with their inputs, and
every tool with its arguments and data fields), so `vaf_builder` takes
names instead of guessing them when it writes a draft (task
`vaf_draft_flow`); a tool step `check_flow_draft` checks it,
and with errors a correction (task `vaf_correct_flow`) gets only that draft
and its problems (and the *Flow to change*, whose parts the request leaves
alone it keeps; a draft cut off at the context limit gets its missing
parts from there), up to two times; then the check again. An answer that
ends inside its code block is reported as cut off (`vaf_builder` has
`num_ctx: 65536` for that reason). Every round is a
step you can open, and the run record shows how the flow came about. The
result is the flow and its new task as code blocks with what the last
check found; **→ Flow editor** and **→ Task inspector** under it take them
into their editors, unsaved. Give it *Flow to change* (a flow's complete
file) to change a flow, or *Name of the new flow* for the name it gets
(the builder beside a new, empty flow fills it in, and the flow taken
over keeps that name: one flow, not a second one of the builder's
naming). Unsaved edits in the editor (a build taken over, an edit) are kept per
flow across leaving the view and reloads and come back when the editor
opens; starting a run with such edits asks first: *Save and run*, *Run
the saved file* or *Cancel* (a run always starts the saved file). The builder panel remembers its last run per flow across
reloads: come back after a long build, open the flow's *Edit ›
Builder*, and its result goes into that flow. In a flow, `check_flow_draft` returns data:
`{errors, warnings, report, answer, flow, task_files, agent_files, outline}`.

The check finds what is wrong, not whether the design is good: a date
filter on an agent instead of a script, reminders per invoice where the
request said per customer. So the result ends with **Before you save: the
design**: the steps as facts (what runs on which model, whether it
thinks, with how many tools, what a loop goes over, where a person
reviews, what runs without asking) and a few questions to check them
against, among them whether thinking and the largest model sit only in
the step that judges, and whether text in a fixed form is written and
read back by scripts. The questions are the
list `DESIGN_CHECKLIST` in the flow's `result` script: change or add your
own there.

Three more mistakes have one fix and are repaired in *Build a flow*, with a
hint to the model: a field of a result that is a list or text
(`steps.paths.results` on a script's list, `steps.joined.text` on a
script that returns text: it becomes `{{ steps.paths }}`), a flow
whose frontmatter lacks its closing `---`, and one whose `---` stands
before `steps:` or before the step list (it moves after the steps, and
`steps:` is added). An answer none of whose code blocks is a flow gets
that as its error, not a YAML error about its first line. The check knows a script's
result is text when every `return` gives a string, an f-string, `str()`
or `"…".join()`.

**Changing a flow changes its agents and tasks too.** With *Flow to
change* the builder gets the files of the project's agents and tasks that
flow uses (step `blocks`); to change one (an agent's `think: false`, a
task's prompt or fields) it answers with the complete file under the same
name; when only that file changes, with just that file (the flow stays as
it is, and the check takes it as it is in the editor). The check names each such file with a warning ("replaces
agents/source_rater.md when it is taken over"), and **Take over all**
saves over it: git keeps the old version. A file **another flow uses
too** is not changed: the change goes into a copy, `rate_source_v2` (the
next number free), which this flow uses, so the other flow runs as
before. The building blocks say for each file which flows use it; a
draft that changes a shared file anyway is an error naming the copy.
Rather two files than a broken flow: you merge them later, after
comparing them, if you want. The agents and tasks built into
VAF (`vaf_builder`, `vaf_draft_flow`, …) are not a flow's to change: a
draft's file with such a name is an error.

### Trial run

With *Example inputs* (`name: value` lines such as
`file: rechnungen.csv`, or just the value when the flow has one input
without a default; a field in the builder panel) the builder names
the flow's inputs after them, and a draft without check errors runs on
them. Really run: tools marked read-only (reading files, the knowledge
base, the inbox) and the draft's Python scripts; loops on their first two
items (five when the loop has `on_error: collect` or `continue`: it expects
failures, and a few paywalls should not leave the steps after it untried). Not run: agent steps (a sample in the shape of the task's
`output_schema`, or a text), tools that change something (a sample of
their data), review steps (the form's defaults) and decisions (the first
option). What fails there (a column the file does not have, a script that
trips over a record) is an error for the next correction round; a loop with
nothing to go over is a hint. When an example value names something that
is not there (a folder, a file), the correction keeps the flow: the example
is wrong, and the tool's message names what is there (`Folders in
'knowledge': …`). A failure inside a loop whose `on_error` keeps
it is the flow working as written: the summary counts it, it is no problem. After a sample of unknown shape (a sub-flow)
a failure is only a hint, since it may be the sample's. The result names
what the trial did ("ran for real: websearch × 3, scrape_website × 2, script
dedupe; samples for: evaluate × 2, review; loops on their first 2 items"),
also when it found nothing: a quiet trial looked like none. The check reads
contracts, the trial meets the data.

### Design review (experimental)

With the start option *Design review by
a model* (a checkbox in the builder panel) the agent `vaf_flow_reviewer`
answers these questions after the check, from the request, the outline,
the files and what the flow's tools give (their data notes: without them
it guessed that `scrape_website` gives a dict) (task `vaf_review_flow`): ✓ ok, ⚠ concern or ? unsure, each with
a sentence naming the step, beside the question in the result. It is a
second opinion, not a verdict, and it does not start a correction: you
decide; its concerns stand on top of the result, under the check's.
`vaf_flow_reviewer` runs without its thinking phase (`think: false` in
its file): it judges, it does not plan, and with thinking a review took as
long as the whole build. The checklist leaves out what the check already
reports (a review before `approve: true`). A model rarely finds fault with its own draft, so give
`vaf_flow_reviewer` another model than `vaf_builder`'s (its file in the
Agents view). Questions it cannot judge from the files (does the folder
exist, how large is the file) it should answer with ?.

For many items or much data the builder's skill (`flow_authoring`) names
one pattern, divide and conquer (map-reduce): prepare without a model (a
tool reads, a script filters and groups), a loop with one agent call per
item or group, a script that joins the results. An agent step gets only
what it needs for its judgment, its prompt and answer below about half of
its context; the building blocks give each agent's `num_ctx` so the
builder can size a step, its model and "thinking off" for an agent with `think: false` (the skill
gives the judging step the largest model with thinking, the rest small models without; a merging
step only when there are several parts; a fixed format read back by a script), and the step's card shows afterwards how full
the context got. One text whose judgment depends on all of it (a meeting
transcript, a contract) goes whole to one agent with thinking on while it
fits; parts only for what does not (a book, a folder): parts lose what
crosses them, a correction or a summary (measured on the model benchmarks
page, *The long meeting*). A task the draft
brings counts under the file name the task inspector gives it
(`name: Categorize Emails` → `categorize_emails`), and invalid header fields
(`inputs`, `output`) do not hide the steps' problems. When no agent of the
project fits a step, the builder writes one along (text work: an agent
without tools, `max_tool_turns: 0`); the check takes it as existing and
reports a tool it names that VAF does not have, and **→ Agent inspector**
takes it over. Save agent and task first, then the flow. One mistake every
model made in every run, a value with `: ` in it (`description: Sorts
mail: todo or later`, which YAML reads as a new key), the flow quotes
itself and reports as a hint: the files in the result have the quotes,
and the draft's other problems come in the same round. In a chat the check
reports it as an error, so the file you take over is the one that loads.

### A big job in small steps

A local model does better with several
small, focused steps than with one long prompt. The template flow
*Summarize a document* shows the pattern: a tool step reads the
document's outline, a script plans the parts, a loop reads and summarizes
one part per agent call, and one more call combines the summaries.
A larger example with small skills, scripts and a review step is the
German pack [Arbeitszeugnis](../examples/arbeitszeugnis.md).

## Keeping things together: sub-folders

Agents, tasks and flows may sit in sub-folders of `agents/`, `tasks/` and
`flows/`, skills in a folder of `skills/`, so what belongs to one job is
easy to find, for example:

```
agents/invoices/invoice_reader.md
tasks/invoices/invoice_items.md …
flows/invoices/check_invoice.md
skills/invoices/invoice_rules/SKILL.md …
```

- **The name stays the id:** a step says `agent_id: invoice_reader` and
  `task_id: invoice_items`, wherever the files are. Moving a file
  to another folder (in the file manager or with git) breaks no
  reference; a path (`invoices/invoice_reader`) is not an id.
- **Names are unique per kind:** of two files with the same name, the one
  nearer the top counts (then the first in name order); the other is
  ignored and the log says so.
- The selectors list the files directly in the folder first, then each
  sub-folder's as *folder › name*. The inspectors and the flow editor save
  a file where it is; new ones go directly into the folder.
- Folders whose name starts with `.` or `_` are left out (e.g. `_drafts/`).

## Steps

| Type | What it does | Result (`{{ steps.<id> }}`) |
|---|---|---|
| `agent` | Runs an agent with a task; `inputs` fill the task's variables | The agent's answer (text, or an object if the task has an output schema) |
| `tool` | Calls one tool (the same the agents use) without a model; the inputs are its arguments | The tool's value: data (dict/list, or JSON it returns) or its text |
| `script` | Runs an inline Python function (in the flow file) or a CLI command | The function's return value / the command's output |
| `flow` | Runs another flow of the project (a sub-flow) as one step | The sub-flow's `output`, or its last result |
| `loop` | Runs its `steps` (or a sub-flow) for every item of a list | A list with what its last step gave per item, in item order: that value itself, not keyed by the step's id (`output_mode: last_only`: only the last) |
| `condition` | Runs `then` or `else` depending on an expression | The result of the branch that ran |
| `decision` | Answers `questions` about a `state` with probabilities, in one call without generated text ([below](#decisions-decision)) | Per question its answer: `choice`/`probability`/`confidence`, `yes`/`probability`, or `score`/`level` |
| `hitl` | Waits for a person: shows `message` and `show`, asks the `form` | A dict of the answered fields |

### Fields

A field no step has is an error, not ignored: a typo (`agnet_id`) gets a
*Did you mean*, and an agent's option on a step (`think: false`,
`temperature`) the hint that it belongs in the agent file, where it holds
in every flow.

| Field | Steps | Meaning |
|---|---|---|
| `id` | all | Unique name; later steps use the result as `{{ steps.<id> }}` |
| `name` | all | Optional label in the UI |
| `inputs` | agent, script, flow, loop | Values for the task variables / function parameters; templates allowed |
| `agent_id`, `task_id` | agent | File names in `agents/` and `tasks/` without `.md`, also of files in sub-folders ([below](#keeping-things-together-sub-folders)). A task can also be tried in the chat: 📋 in the Workbench |
| `session_history` | agent | `true`: the agent sees the session's chat history. Default: the flow's `session_history`, which defaults to `false` (every step isolated) |
| `tool`, `approve` | tool | Name of the tool ([reference](../reference/tools.md)); `approve: true` lets a tool that needs approval run |
| `script` | script | Name of an inline function (a ```` ```python #name ```` block in the flow file) or a command |
| `execution_mode` | script | `auto` (default), `python` or `cli` |
| `timeout` | script | Seconds |
| `over` (or `loop_over`, `items`) | loop | The list to iterate, e.g. `"{{ steps.topics }}"` or `"{{ inputs.brands }}"` |
| `item_var` | loop | Name of the current item (default `item`): `item_var: query` → `{{ query }}`. `loop` only counts: `loop.index`, `loop.index0`, `loop.total`, `loop.is_first`, `loop.is_last`; `loop.item` (as other flow tools write it) does not exist, the check says so |
| `concurrency` | loop | Parallel iterations (default 1); useful up to Ollama's `OLLAMA_NUM_PARALLEL` |
| `output_mode` | loop | `all` (default) or `last_only` |
| `on_error` | loop | `fail` (default): a failed iteration fails the loop · `continue`: skip failed iterations (the result lists only the others) · `collect`: keep their place with `{error, failed_step, item}` |
| `flow_ref` | flow, loop | Id of a flow in `flows/` (file name without `.md`). In a loop: runs once per item instead of nested `steps` |
| `condition` | condition | Expression on earlier results, e.g. `steps.classify.category == 'invoice'` (`{{ }}` optional) |
| `then`, `else` | condition | Steps of the two branches (one may be omitted) |
| `state`, `questions`, `model` | decision | What is decided about (text or a result, templates), the questions by name, the System One model (default `VAF_DECISION_MODEL`) |
| `message`, `show`, `form` | hitl | Text for the reviewer (Markdown, templates), what to review, the fields to fill in |

### Scripts (`script`)

`script` names, in this order (`execution_mode: python` stops after 2,
`cli` starts at 3):

1. a function in a ```` ```python ```` block of the flow file: `inputs` are
   its arguments, its return value is the result (anything JSON cannot hold,
   e.g. a date, becomes text; `async def` works too);
2. `scripts/<name>.py`: its function `<name>` or `main`, with the inputs it
   accepts;
3. a command: a file in `scripts/` or a program on the PATH, with arguments
   if you like (`pandoc --version`). The input `args` adds arguments, the
   other inputs become environment variables (`topic` → `$TOPIC`, never
   replacing one that is set, e.g. `PATH`). Its output is the result
   (parsed if it is JSON).

A name that is none of the three is an error of the check (before, it
passed as a command and failed only in the run): VAF has no built-in
scripts.

Each script runs in a process of its own, in the project folder, with the
project's `.env` (e.g. an API key a script needs) but not VAF's own
settings. `print()` output does not end up in the result; if the script
fails, its last lines are shown with the error, which names the line
(`in parse, line 3 of the code block`). After `timeout` (default 120 s)
the script is stopped, with any processes it started; so is a script whose
run is cancelled. A subprocess is not a sandbox: scripts run with your
rights, like anything else in the project.

### Tools (`tool`)

A `tool` step calls one of VAF's tools directly, without a model: fast,
the same every time, no tokens. The inputs are the tool's arguments.

```yaml
- id: outline
  type: tool
  tool: knowledge_file_outline
  inputs:
    file_path: "{{ inputs.file }}"
- id: summaries
  type: loop
  over: "{{ steps.outline.sections }}"
  item_var: section
  steps: [...]
```

- **Try it in a chat first:** an agent with the tool shows what it takes
  and returns; the step calls it the same way, through the same checks
  (arguments, paths inside the project, URLs) and with the same context:
  the project, the flow's session (its work folder and history), the flow
  as the caller (a private memory fact belongs to the flow). Every call is
  in the tool call log.
- **Lists:** an argument that takes a list (`smtp_send_email`'s
  `to_addresses`, *list of text* in the reference) gets one in brackets,
  also for a single value: `to_addresses: ["{{ inputs.reply_to }}"]`. A
  plain text, text around a template or a flow input that is not a list
  is an error of the check; a step's result is checked when it runs.
- **Result:** in a flow, tools that offer data return data instead of the
  text a model reads: `imap_read_emails` gives `{emails: [...], matches}`,
  `analyze_tabular_file` `{rows: [...]}` (at most 100 rows at once; a
  longer table is an error, read it in ranges `0-99`, `100-199`, …; its
  `rows` argument picks row numbers, so `rows: 100` reads row 100 alone,
  and the check says so), `websearch`
  `{results: [...]}`, `render_typst`, `download_file` and
  `imap_download_attachments` `{files: [...]}`, `imap_list_folders`
  `{folders: [...]}`, `search_tabular_file_rows` `{rows: [...], matches}`,
  `knowledge_search` `{hits: [...]}`, `geocode_search` `{places: [...]}`,
  `route_planner` `{distance_km, duration_min, ...}`,
  `get_current_datetime` `{date, weekday, week, ..., saturday, sunday}`;
  the editor and the [tool reference](../reference/tools.md) show it as
  *Data in flows*.
  So a loop goes over `{{ steps.mails.emails }}`. `knowledge_file_outline`
  gives `{sections: [...], windows: [...]}` (its JSON text is read as data).
  Other tools give their text, and the reference says so (*text: …*); the
  check reports a field of it (`steps.read.text`) as an error: pass
  `{{ steps.read }}` itself. Every tool for flows says what it gives. A
  field that needs an argument says so too (`imap_read_emails`: *body
  only with include_body*): without `include_body: true` the check reports
  `email.body`. In a flow a tool does not cut data short unseen: more rows
  or matches than it gives at once is an error that says how to read it all. A tool error fails the step (in a loop: see
  `on_error`). `knowledge_fetch_context_window` reads at most 10 chunks
  before and after a hit; in a flow more is an error (a chat model gets the
  10), since a chapter cut short would go unnoticed: read sections with
  `knowledge_file_outline` and `knowledge_fetch_chunks`.
- **Approval:** there is no approval card in a tool step. A tool that needs
  a person's approval (sending or deleting mail, API calls other than GET)
  runs only with `approve: true` on the step; the call is written in the
  flow. Put a review step before it, so a person sees what will be sent:
  `approve: true` with no review step before it (in its block, or before
  the loop it is in) is an error of the check, since the tool would run
  unasked.
  One exception: `smtp_send_email` whose `to_addresses` (and
  `cc_addresses`, if any) are written as fixed values,
  `to_addresses: ["you@example.com"]`, needs no review: it reaches only
  the addresses the flow's author wrote, e.g. a mail chat that always
  answers you. A template there (`["{{ inputs.reply_to }}"]`) still needs
  the review: an input can be set from outside (a trigger's mail,
  `start_flow`), a step's result comes from a model.
  Where a tool asks only for some calls (`imap_set_flags` for `\Deleted`,
  `generic_api_request` for methods other than GET), the check looks at
  the arguments written into the step: `flag: \Answered` needs nothing,
  `flag: \Deleted` without `approve` is an error, and a value that is a
  template (known only at run time) gives a warning. The example flow
  *Answer an email* (`answer_email`) shows it: an agent drafts, a person
  edits the draft in a review step, then `smtp_send_email` with
  `approve: true` and `imap_set_flags` run as tool steps. These examples
  need no code at all:
  - *Sort the inbox* (`sort_inbox`): the agent suggests folders as data,
    the review shows them as tables, then a loop per folder creates it if
    it is new and moves the mails.
  - *Write an invoice* (`write_invoice`): a small agent turns free item
    lines ("6h consulting at 95 €") into data, you check the table,
    `render_typst` makes the PDF (the template adds dates, sums and VAT),
    optionally mailed.
  - *Personal serial letters* (`serial_letters`): `analyze_tabular_file`
    reads a contact list as data (a CRM export in
    `knowledge/`), the model writes one text per contact from that row
    only, you check all drafts on one page, then a loop renders a PDF per
    letter and optionally mails it.
- **Not every tool:** tools that only help a model think are not for tool
  steps: `load_skill_profile`, `load_skill_resource` (use an agent step
  whose agent has the skill) and `run_sub_agent` (use an agent step). The
  session history tools run, but rarely help: a flow has its results as
  `steps.<id>`. The [tool reference](../reference/tools.md) says so under
  **Flows**.
- The consistency check reports an unknown tool or one not for flows,
  arguments that are missing or unknown, and a tool that needs approval
  without `approve`. It also knows the fields of a tool's data (from the
  reference's **Data**): `{{ steps.mails.matchs }}` is an error, and in a
  loop over `{{ steps.mails.emails }}` so is `{{ email.id }}` (the records
  have `email_id`), with the closest field named. It knows what loops and
  inline scripts return, too: a loop's result is a list (`steps.each.results`
  is an error: use `steps.each`), and a function whose returns are plainly
  a list or a dict with fixed keys has those fields, no others.
- In the editor, the tool list offers only tools for flows; choosing one
  shows what it does and maps its required arguments to flow inputs
  (change them to fixed values where they are).

A tool step fetches with VAF's means (knowledge, mail, tables, the web); a
script step computes with the result (`inputs: "{{ steps.outline }}"`).

Four tools do what flows that change a text otherwise need a script for.
`split_text` cuts a text into numbered paragraphs, lines (text from a PDF)
or sentences, for a loop that works part by part; `merge_texts` puts the
parts together again, without a model's lead-in line, and takes the
original where a part was left out.
`apply_text_edits` builds a model's suggested changes (old → new, new
passages after a given one) into the text word for word, tolerant of line
breaks from a PDF, of quotation marks and of a comma between words, and lists what it did not find;
`compare_texts` shows which sentences a model's revision changed, counts
words and names passages that should have stayed. Together they let a
flow change a text without a model rewriting what it was not asked to.

The template flow **Proofread a text** (`proofread_text`) shows the
pattern at its smallest: spelling, grammar and punctuation of any text,
paragraph by paragraph, each in one call with the agent `proofreader` (no tools,
no thinking, one job), then `merge_texts` and `compare_texts`, so every
correction is shown. Other flows run it as a sub-flow at the end, where it
also catches the mistakes earlier model steps made. One job per step keeps
the context small; a small model (gemma4:12b) is enough for it.

### Sub-flows (`flow`)

A `flow` step runs another flow of the project with its own steps, in the
same run and session. `inputs` fill the sub-flow's declared inputs (checked
like a start form: types, required fields, defaults); its `output` (or its
last result) is the step result. In the run view its steps appear inside the
step's card; restart works from top-level steps, like in loops.

```yaml
- id: offer
  type: flow
  flow_ref: write_offer
  inputs:
    customer: "{{ inputs.customer }}"
```

A loop with `flow_ref` and no `steps` runs the sub-flow once per item; the
item is passed as the input named like `item_var`, plus the loop's other
`inputs`. A flow cannot run itself (directly or through others), and
sub-flows nest at most 5 levels. The consistency check reports unknown
flows, unmapped required inputs and inputs the sub-flow does not declare.

### Started from the chat

An agent with the tools `start_flow` and `get_flow_run` (Trico, with the
skill `run_flows`) starts a flow for you after your approval, e.g. "write
an invoice to Müller, 6 hours consulting at 95 €". The run appears under
Flows like any other, with its own session: open *Flows* in the left
menu and choose the flow; the steps in the middle show its progress, and
a review waits there (not in the panel beside the chat, which shows the
flow file until there is a result). Coming back to *Flows*, the view
opens the flow and run you had open last, unless a newer run of that flow
runs or waits for a review: then that one. When it stops or waits for a
review, the agent gets a note with your next message (a long result
shortened, with how to read on); it cannot write to you on its own (see
[tools](tools.md#flows-from-the-chat)).

### Errors in loops (`on_error`)

By default one failed iteration fails the loop (and the run). With
`on_error: continue` the failed iterations are left out of the result, with
`collect` they keep their place as `{error, failed_step, item}`, so a later
step can report or retry them. Either way the loop's step state lists them
under `failed_iterations`, and the log has a warning per failure.

### Templates

Values in `inputs`, `over`, `condition`, `message` and `show` are Jinja
templates:

- `{{ inputs.topic }}` — a flow input
- `{{ steps.draft }}`, `{{ steps.classify.category }}` — results of earlier steps
- `{{ topic }}`, `{{ loop.index }}` — inside a loop: the current item and index

A value that is only one expression keeps its type: `"{{ steps.topics }}"`
is a list, not the text of a list. Unknown names are errors (no silent empty
strings), and the consistency check finds most of them before a run starts.

Small glue needs no script; Jinja's filters and tests do it (the example
flows use these):

| For | Write |
|---|---|
| one field of every item | `{{ group.emails \| map(attribute='email_id') \| list }}` |
| leave out what the reviewer named | `... \| reject('in', steps.review.skip) \| list` |
| a name among the folders | `group.target_folder not in (steps.existing \| map(attribute='name') \| list)` |
| a loop over two lists side by side | `over: "{{ range(steps.drafts \| length) \| list }}"`, then `steps.drafts[i]`, `steps.contacts.rows[i]` |
| an optional field | `steps.drafts[i].get('body')` |
| text by language | `{{ 'Rechnung' if inputs.lang == 'de' else 'Invoice' }}` |
| a safe file name | `{{ inputs.number \| replace('/', '-') }}` |
| the first line of a text | `{{ inputs.sender.splitlines()[0] }}` |

## Inputs

A flow can **declare its inputs**. Then the run view shows a typed start
form, `vaf flow run` checks `-i` values, and the consistency check compares
the steps with the declaration.

```yaml
inputs:
  - name: brands
    type: list
    label: Brands
    description: One brand per line
  - name: depth
    type: number
    default: 2
    required: false
```

| Field | Meaning |
|---|---|
| `name` | Used as `{{ inputs.<name> }}` |
| `type` | `text` (default), `textarea`, `number`, `bool`, `choice` (with `options`), `list` (one item per line, commas or a JSON array), `file` (a file the person uploads or picks from the workbench; see below) |
| `label`, `description` | Shown in the start form |
| `default` | Used when the field is left empty |
| `required` | Default `true` (a `bool` is never empty): an input that may stay empty needs `required: false` (the check reports one whose label or description says "optional" without it). Left empty, a text is `""`, a list `[]`, a number or file `null` |

**A file from the person** (`type: file`, in the start form and in a
review step's form): the field has two buttons, *upload* (from this
computer) and *pick* (a file of the workbench: any run's work folder or
`uploads/`). The start form uploads to the workbench folder `uploads/`;
when the run starts, the file is copied into the run's work folder and
the input's value is its name there, so `read_file` and the other tools
read it (they reach only the run's own files). A review step's form
uploads straight into the run's folder. Nothing outside the workbench can
be taken. From `vaf flow run` or the API the value is a path in the
workbench (`uploads/transkript.txt`). A folder trigger fills a `file`
input the same way.

When a run starts, values are converted to their type, defaults applied, and
missing or unknown inputs refused — nothing runs with bad inputs. The check
reports a step that uses an undeclared input as an error, and a declared
input that no step uses as a warning.

Flows without `inputs:` still work: the run view offers the names the steps
use in a free-form editor. In the editor, **Flow inputs › Declare from
steps** writes the declaration for you (an input a loop iterates over
becomes a `list`).

## Decisions (`decision`)

*Experimental:* a decision step needs **Ollama v0.35 or later** and a
**System One model** (e.g. `nimble`, set as `VAF_DECISION_MODEL` or per
step as `model:`). It does not write text: it answers questions about a
state with the model's probabilities, all questions in one call. A
condition after it routes on the answer, and can also ask how sure it is:

```yaml
- id: triage
  type: decision
  state: "{{ inputs.body }}"          # text or a result, e.g. {{ steps.mail }}
  questions:
    team:
      type: choice                     # one of 2-26 options
      instructions: Which team should handle this ticket?
      criteria:
        billing: Payments and refunds
        technical: Software errors
    urgent:
      type: yes_no                     # the probability of yes
      instructions: Are customers blocked right now?
    impact:
      type: score                      # a place on a scale of 2-26 levels
      instructions: How many people are affected?
      criteria: [one person, a team, everyone]
- id: route
  type: condition
  condition: steps.triage.team.choice == 'technical' and steps.triage.team.confidence > 0.7
  then: [...]                          # sure enough: go on automatically
  else: [...]                          # not sure: e.g. a review step
```

The result has one answer per question:

| Kind | Answer |
|---|---|
| `choice` | `{choice: billing, probability: 0.94, confidence: 0.83, probabilities: {billing: 0.94, support: 0.06, …}}` |
| `yes_no` | `{yes: true, probability: 0.96, confidence: 0.76}` (the probability of yes; a vague message gave 0.59 with confidence 0.02) |
| `score` | `{score: 0.93, level: annoyed, confidence: 0.82, probabilities: {angry: 0.07, annoyed: 0.93, …}}` (zero-based, may be fractional; `level` is the nearest level; probabilities by level) |

(Real answers of `nimble` for the double-charge message of *Triage a
message*; the decision step took 6.5 s including loading the model.)

- Two thresholds to route on: `probability` is the chosen option's own
  probability, `confidence` is stricter, it measures how concentrated all
  probabilities are (1 minus their normalised entropy: 0.94 for billing
  gave 0.83; a vague message with 0.84 for support only 0.57, and went to
  review). Every kind has a `confidence`, so "sure enough" means the same
  for all three; for `yes_no` VAF computes it the same way (System One
  reports none there): 59 % yes is a confidence of 0.02, so do not route
  on `.yes` alone. Neither says whether the answer is right: a confident
  wrong answer is possible. Try a new
  decision on real cases before it acts on its own, and keep a review step
  for the unsure ones.
- **Sorting first:** the decision answers every case, an agent (or a
  person) only those below a confidence threshold. Whether that works is
  measured, not assumed: in one test (six grades, 157 sentences) `nimble`
  hit 86 % at a confidence of 0.9 or more (the agent 87 % on the same
  sentences) but about 45 % below 0.7; with a threshold of 0.8 half the
  cases went to the agent and the result matched the agent alone
  ([example](../examples/arbeitszeugnis.md#sorting-first-measured)). Measure
  it on cases of your own before you pick a threshold.
- Why not an agent step that writes a category? A decision cannot answer
  outside the options, and its probabilities make thresholds possible
  ("only when it is sure"): an agent says "urgent: yes" where the decision
  says 68 %, confidence 0.09, a coin flip. Speed depends on the setup: 2.6 s
  for three questions with `nimble` loaded, but a fast chat model (a
  mixture-of-experts model with multi-token prediction) wrote the same
  answer as JSON in about the same time (2026-10-03). The price: the
  decision model needs its own memory (`nimble`: 8.9 GB VRAM) next to the
  chat model; with little VRAM the two push each other out.
- `instructions` and `state` take templates; the check reports unknown
  references and answers that are not questions of the step
  (`steps.triage.tem`).
- In the editor, a decision card lists its questions: name, kind, the
  question, and options or levels one per line (`key: description`); the
  answer's references are offered to the steps after it.
- Fails with a clear message when the server is too old or the model is
  missing (`ollama pull nimble`). `vaf setup` shows both before a run:
  the Ollama version, and the decision model (`--with-decisions` pulls it).
- YAML reads the keys `yes:` and `no:` as true and false; in `criteria`
  VAF reads them back as the words, so `yes: …` / `no: …` work as written.
- The example flow *Triage a message* (`triage_message`, pack
  `entscheidungen`: `vaf examples add entscheidungen`) shows the whole
  pattern: three questions, routing above a confidence threshold, a review
  step with the model's guess pre-selected below it.
- *Compare decision and agent* (`compare_decision_agent`, with the task
  `classify_message`) sorts the same message twice, by a decision step and
  by an agent step that writes JSON (`data_extractor`: no tools, no
  thinking), and shows both answers side by side; the durations are on the
  step cards. Run it on your own messages to see the difference.

## Review steps (`hitl`)

The run stops with status `awaiting_input` until someone answers in the run
view (also for runs started with `vaf`). The form uses the same field types
as inputs; defaults may be templates, e.g. `default: "{{ steps.draft }}"` to
let the reviewer edit a draft. A `hitl` step without `form` is a simple
*Continue* gate.

A decision the reviewer makes with a click is a `buttons` field: each of
its `options` becomes a button that sends the form, and the step's result
holds the option clicked, so there is no separate *Submit* (the first
option is the highlighted one). One `buttons` field per form; not for flow
inputs, whose form has its own Start button. `options: [yes, no]` are the words
(YAML would read them as true and false), numbers too.

The check warns about a review answer that changes nothing: a form field
no later step reads (the list you edit is not the one the next loop
takes), and buttons no `condition` reads (*cancel* runs the same steps as
*OK*). A review whose answer is the result of its loop, its condition
branch or the flow (the last step, no `output`) is read by whoever reads
that.

```yaml
form:
  - name: notes
    type: textarea
    required: false
  - name: next
    type: buttons
    options: [Adjust, Done]          # condition: steps.review.next == 'Adjust'
```

`show` takes text or data. Data is shown readable, no formatting script
needed: a list of short records as a table, records with longer texts
(e.g. letter drafts) one after another, nested lists as tables inside them.

## The result (`output`)

When a run finishes, its result opens in the inspector column: Markdown as
text, a list of records as a table, other data the way a review step
shows it (fields, records as tables inside; copy and download give JSON), with copy, download,
*Open session in the Workbench* to continue in the chat and *Files of this
run* for the run's work folder in the file browser; below it the
results of all steps. A failed run shows its error there and *Retry at this
step*. The session in the Workbench holds the whole run: the agent
steps' turns, and the script, tool and decision steps as collapsed cards
with their inputs and result (a long result is cut there at 20,000
characters; the run record has it whole). Agents do not get these steps
in their history; they find them with the session history tools. The **Result** button in the status line brings it back; if the
inspector holds a file you opened, it is not replaced and the button
pulses instead. Selecting a flow or run without a result (no run yet, or
one still running or waiting) takes the previous result out of the
inspector, so it never shows another run's result.

### The run record

*Run record* (next to *Files of this run*, or `vaf flow record <run id>`)
shows what happened in a run, for someone who was not there, as one
Markdown document:

- the run: flow, status, times, session, what started it, the inputs;
- every step in order (loops and sub-flows included) with its inputs,
  result, time and error; for agent steps the model, agent, task, options,
  tokens, the speed (prefill and generation in tokens per second: the
  same tokens taking much longer than in another run is the machine,
  e.g. a second run on the same model), the system prompt (if the project
  keeps them, see below), the instruction as the agent got it, its thinking, each tool
  call with arguments, approval decision and result (from the tool call
  log), and the answer; for decision steps answer, probability and
  confidence; for review steps what the person saw and answered, and when;
- the result, and agent calls no step names (an earlier attempt, a
  sub-agent).

Nothing is recorded for it: it is put together from the run, its agent
turns in the session history and the append-only tool call log. When a
run ends (completed, failed or cancelled) it is written into the run's
work folder as `run_record_<id>.md`, so it stays when the run is removed
from the run history; *Run record* writes it anew with the state of now.
Each record ends with what it cannot show yet: which version of the
flow, agent, task and skill files ran, the exact model behind a name, and
what a decision step was asked.

**System prompts in the record:** with `RECORD_SYSTEM_PROMPTS=true` in the
project's `.env`, each agent turn keeps the system prompt it was sent (in
its telemetry), and the record shows it with the agent step, once per
distinct prompt ("the same as at …" for the other steps of a loop). Off by
default: with preloaded skills it is thousands of tokens per turn, too
much for runs kept only for benchmarks. Without it the record says so at
its end. Before a run, the agent inspector's *System prompt* chip shows the prompt without
keeping anything ([agents](agents.md)).

Documents the run created (a PDF from `render_typst`, a chart as PNG or
SVG, found in the results of all steps, also inside branches and loops) appear under **Documents** as
thumbnails; a click opens the document in the inspector, page by page, with
download; its ✕ goes back to the result.

Which value is the result:

```yaml
output: report                       # the result of the top-level step 'report'
output: "{{ steps.report.text }}"   # or an expression on the step results
```

Without `output`, it is the result of the last top-level step that produced
one; review steps do not count (their result is the decision), a condition
step does (its result is the last result of the branch that ran; a
nested condition that ran no branch does not count, so "mail it only if
asked" at the end of a branch keeps the document before it as the result). Declare `output`
when the last step is not the result, e.g. when it only sends the report by
mail. The consistency check reports an `output` that names an unknown step.
`vaf flow run` prints the result, `--json` has it as `output`.

## Runs, sessions and control

- **Where you left off:** *Flows* opens the flow and run you had open last
  (per project and browser); a deleted run falls back to the flow's latest.
- **Session:** runs happen in a session (a work folder and a chat history).
  By default every run gets a new one; pick or name a session to let runs
  build on each other (and on the chat, if `session_history` is on). The
  chat shows a flow's agent steps live when you open its session.
- **Files in loops:** each pass of a loop works in its own subfolder of the
  session's work folder (`<session>/<loop>_0`, `_1`, …), so parallel passes
  never overwrite each other's files. A pass reads the session's files and
  its own; a file one pass creates is for the later steps of the same pass
  (render and send in one pass, as *Personal serial letters* does), not for
  a later loop.
- **Pause / step mode:** *Pause* stops the run after the step running now,
  inside a loop or a sub-flow too: a loop of agent calls stops after the
  current call, iterations running in parallel each finish their step
  (nothing running is cancelled). *Resume* goes on from there; what
  finished is not run again. Step mode pauses after every top-level step.
- **Restart from a step:** earlier results are kept, later steps run again.
- **A flow changed while its run waits:** a run goes on only with the
  flow it started with (its steps, inputs, scripts and output; the text
  around them does not count). Changed after a pause, a failure or while
  a review waits, *Resume* and *Submit* say so instead of going on: a step
  added before the review would otherwise run after your approval, a
  version you never saw. *Restart from a step* takes the flow as it is
  now (earlier results are kept), or start it again. Agent and task files
  are read when their step runs: a corrected agent counts for the steps
  still to come.
- **What an agent step cost:** its card's header shows the model, the
  seconds and how full the context got (`ctx 22 % of 32,768`, with ⚠ from
  85 %); opened, it shows the tokens in and out, the model calls and where
  the time went (model, tools, loading the model). A flow is there to give a
  local model one piece of work at a time: a step near its `num_ctx` does
  too much at once, so split it, give it less data (a script before it),
  fewer tools, or more `num_ctx`. *Build a flow* shows the same per round.
- **Consistency check:** runs before every start and in the editor; errors
  block the start (you can start anyway).
- **Approvals:** a tool that needs approval (sending mail, …) shows an
  approval card on the step; see [tools](tools.md#approvals).
- **From cron:** [`vaf flow run`](../reference/cli.md); while VAF runs, a
  flow's own [triggers](#triggers-flows-that-start-themselves) do it.

## Triggers: flows that start themselves

A flow can start on a schedule, for every file dropped into a folder, for
every new mail, when a tool it watches finds something, when its secret
URL is called, when another flow's run ends, or when a document was
indexed, while VAF runs, with the inputs you give it:

```yaml
triggers:
  - id: weekly                # optional; default: its kind, numbered
    schedule: "0 7 * * 1"     # cron: Mondays at 7:00, this computer's time
    inputs: {client: miller}  # checked like the start form
    session: weekly-miller    # optional: all its runs in one session
  - every: 15m                # or an interval: 15m, 2h, 1d (at least 1m)
    catch_up: none            # missed runs: last (default) or none
  - folder: scans                # a folder of .forge/inbox: a run per new file
    pattern: "*.pdf"          # optional: which files (a list works too)
    move: true                # optional: move the file into the run (default: copy)
  - mail: VAF/Invoices        # or a mail folder: a run per new mail
    search: 'FROM "billing@acme.com"'   # optional IMAP search
    move_to: VAF/Done         # optional: where the mail goes once its run started
  - watch:                    # or a read-only tool, called every so often
      tool: generic_api_request
      args: {url: "https://api.example.com/stock/4711"}
      every: 15m
      when: "data.quantity < 10"
    inputs:
      article: "{{ data.id }}"
  - webhook: true             # or a secret URL: a run per call
    inputs:
      order: "{{ body.id }}"
  - after: write_invoice      # or when a run of another flow ends
    inputs:
      invoice: "{{ run.output.file }}"
  - knowledge: contracts      # or when a document of a knowledge folder is indexed
    inputs:
      document: "{{ file.path }}"
```

**In the editor** you don't have to write this by hand: *Edit* mode has a
**Triggers** section below the flow's description. *Add trigger* offers
the eight kinds; each card shows the fields of its kind, a preview in
words ("Mon–Fri at 08:00", "every new *.pdf file in inbox/"), and the
consistency check's messages for that trigger.

- **Pickers** where VAF knows the answer: common schedules next to the
  cron field, the project's flows for *after*, the read-only tools for a
  watch, the knowledge folders, the declared flow inputs.
- **Inputs of its runs:** *Add flow inputs* adds an entry for every
  declared input the trigger does not set yet. The `{}` menu inserts what
  the event offers: `data`/`item` for a watch, `body`/`query` for a webhook
  (and the keys of its example body), `run.…` after another flow,
  `file.…` for a knowledge document.
- The card's **id** is optional (default: its kind). The on/off state is
  kept under the id, so renaming a trigger switches it off.
- Switching triggers on and off, *Fire now* and the last fires stay in
  *Run* mode (Triggers panel), which shows a saved trigger right away.

### A knowledge folder

**A knowledge folder** (`knowledge: contracts`, `"."` for the whole
knowledge base, optionally `pattern: "*.pdf"`) starts a run per document
once it has been **indexed**, so the flow can already search and read it
with the knowledge tools: summarize it, classify it, note it in a
register.

- The inputs are templates on `file`: `file.path` (as the knowledge tools
  take it), `file.name`, `file.folder`, `file.language`, `file.chunks`,
  `file.size`.
- New or changed documents count; a **Rebuild** of the index (which
  indexes every file again) starts nothing, and neither do documents that
  failed to index. Documents indexed when you switch the trigger on are
  left alone. Indexing by `vaf knowledge reindex` counts too.
- One run after the other; ⚡ *Fire now* takes the most recently indexed
  document of the folder.

### After another flow

**After another flow** chains flows and gives a project an error flow.

- `after: write_invoice` starts this flow when a run of *write_invoice*
  ends; `status:` which ends count: `completed` (default), `failed`,
  `cancelled`, `any`, or a list. `after: "*"` means any other flow.
- **An error flow** is `after: "*"` with `status: failed`: it gets every
  failure of the project, e.g. to mail the error or note it for Trico.
- The inputs are templates on the run that ended: `run.flow_id`,
  `run.status`, `run.output` (its result), `run.error`, `run.results` (every
  step's result), `run.inputs`, `run.session_id`, `run.execution_id`.
- `share_session: true` runs it in the ended run's session: it sees that
  run's files (*Files of this run*) and, with `session_history`, its
  history.
- Ends are found in the project database every 5 seconds, so runs started
  from a terminal or cron (`vaf flow run`) count as much as runs of the
  UI; each end starts one run, one after the other. Ends before the
  trigger was switched on do not count; ⚡ *Fire now* takes the newest
  matching run, as if it had just ended.
- **No loops:** a run remembers the flows whose ends started it. A flow is
  not started again inside its own chain (A after B after A), a chain
  stops after 5 flows, and `after: "*"` never means the flow itself. A
  stopped chain is logged as skipped with the reason.

### A webhook

**A webhook** is a URL that starts the flow: a shop that reports an order,
GitHub that reports a push, Home Assistant, a script, a bookmarklet.

- Switching it on makes its URL, `…/api/v1/hooks/<secret>`, shown in the
  *Triggers* section with a copy button (and by `vaf triggers list`). The
  secret is the only thing that protects it: whoever has the URL can
  start the flow (with what the flow's inputs allow, nothing else). It
  stays the same when you switch the trigger off and on; *New URL* makes a
  new one and the old one stops working at once. Switched off, the URL
  answers 404 like any unknown one.
- The run's inputs are templates on the request: `body` (JSON as data,
  form fields as a dict, anything else as text), `query` (URL
  parameters), `headers` (without credentials like `Authorization` or
  cookies) and `text` (the raw body). A missing field is an error the
  sender sees (422) and the log shows; `{{ body.note | default('') }}`
  makes a field optional, `{{ body.get('customer', {}).get('name', '') }}`
  a nested one.
- POST by default; `webhook: {get: true}` also takes GET (bookmarklets:
  `…?url=…`, read as `{{ query.url }}`).
- **Signed senders:** `signature_header: X-Hub-Signature-256` and
  `signature_secret: GITHUB_WEBHOOK_SECRET` (a setting in the project's
  `.env`) check an HMAC-SHA256 of the body (`sha256=<hex>` or plain hex);
  a wrong signature is refused (401).
- **Repeated deliveries:** senders retry; `once_per:
  "headers['x-github-delivery']"` (or `body.id`) starts one run per event,
  a repeat gets 200 with `duplicate`.
- Each call starts its own run, in parallel (events are not refused while
  one runs; the [job places](../reference/configuration.md#app-settings)
  limit the model load), at most 30 a minute per trigger (429), bodies up
  to 1 MB (413). The sender gets 202 with the run's id.
- `example:` a sample body: the check fills the inputs with it, ⚡ *Fire
  now* sends it.
- **Reaching it:** VAF listens on this computer only. Senders on the same
  computer (scripts, Home Assistant on the same machine, a bookmarklet in
  your browser) call `http://localhost:8000/api/v1/hooks/…` directly.
  Senders on the internet need a tunnel or a reverse proxy that forwards
  **only `/api/v1/hooks/`** to VAF, e.g. Cloudflare Tunnel, Tailscale
  Funnel, ngrok or Caddy with a path rule; set `VAF_PUBLIC_URL` to its
  address so the shown URL is the public one. Never forward the whole
  server: the UI has no login.

### A watch

**A watch** covers every "when X happens in Y" that can be read: a stock
level (`generic_api_request`), a web page that changed (`scrape_website`),
new mails matching a search (`imap_read_emails`), rows of a table
(`search_tabular_file_rows`), knowledge hits.

- `tool` must be **read-only** (the [tool reference](../reference/tools.md)
  marks them) and need no approval with its `args`; the check refuses
  others. It is called every `every` (default `15m`, at least `1m`) with
  its `args` (in the editor: *Arguments of <tool>*, one field per
  argument, below the tool); its result is `data` (the data a flow's tool
  step gets, or its text).
- **`when`** (optional), a condition like in a flow's `condition` step:
  the flow starts when it **becomes** true, once; again only after it was
  false (stock below 10 starts one run, not one every 15 minutes). A
  condition that already holds when you switch the trigger on starts a run
  on the first look.
- **`items`** (optional), an expression giving a list (`data.entries`):
  a run per **new** item, in the order of the list (`list_files`: by
  name, not by when a file came); `item` is the element, `when` can test
  it. New items wait for the previous run and start as soon as it ended
  (checked every few seconds, without calling the tool again).
- **`once_per`** (optional): what makes two events the same, e.g.
  `item.id` (new entries) or `data.version` (a new release); default: the
  item itself, or the condition.
- **Without `when`**: the flow starts when the result **changed** (or a
  new item came); the first look after switching on is the baseline.
- `inputs` take templates on the result: `{{ data.id }}`, `{{ item.title }}`
  (a single `{{ … }}` keeps its type, a number stays a number).
- The *Triggers* section shows when it last looked and what the tool
  returned (or its error). ⚡ *Fire now* calls the tool once: with
  `items` it starts the next **new** item and counts it as seen, like a
  look (the next click takes the one after it); without, it starts a run
  if the condition holds now. Otherwise it says what the tool returned,
  which is how you find the right `when`.
- One run after the other; an event waits while the previous run goes on.

### A mail folder

**A mail folder** turns a gesture into a command: move a mail into
*VAF/Invoices* in your mail program, and a run starts with it.

- The mailbox is the project's (`IMAP_SERVER`, `IMAP_USER`,
  `IMAP_PASSWORD` in its `.env`, the same as for the mail tools). Switching
  the trigger on checks the connection and the folder; it stays off with
  the reason otherwise.
- The run gets the mail as inputs: `email_id`, `mail_folder`, `sender`,
  `to`, `subject`, `date`, `body` (the text, up to 20,000 characters) and
  `attachments` (a list of file names); the attachments are in the run's
  work folder. A flow that declares inputs gets the ones it declares (the
  check wants at least one), a flow without declared inputs gets all.
  With `email_id` and `mail_folder` its agents can use the mail tools
  (reply, move, flag), but only without `move_to`: that moves the mail as
  the run starts, and `email_id` (its number in `mail_folder`) no longer
  finds it. Its text and attachments are in the inputs already, so the
  flow needs no mail tool to read them (not `imap_download_attachments`).
- **Only proven senders** (`senders: you@example.com`, or `@example.com`
  for a whole domain, several as a list): a mail starts a run only if
  its sender is one of them **and** it carries a valid DKIM signature of
  the sender's domain. The From line is written by whoever sends the
  mail, so anyone can write `From: you@…`; the signature is made by the
  sender's mail provider and checked with the key in that domain's DNS
  (a subdomain may sign for its domain). A mail that fails starts
  nothing, leaves no attachment and stays in the folder; the Triggers
  section lists it as *skipped* with the reason ("Not signed", "No valid
  DKIM signature of example.com"). When DNS cannot be asked, the mail
  waits and is tried again on the next look. Forwarded mails and mailing
  lists often break signatures: they do not get in. A flow that acts on
  mails without a review step gets a warning of the check without
  `senders`, e.g. a mail chat with Trico.
- Only new mails: those in the folder when you switch the trigger on are
  left alone; mails that came while VAF was not running are processed when
  it runs again. Moving a mail into the folder counts as new. `search`
  narrows them (IMAP search: `FROM "…"`, `SUBJECT "…"`, `UNSEEN`).
- VAF looks every `poll` (default `2m`, at least `1m`) and reads without
  marking the mail read. Once its run started, `mark_read: true` marks it
  read and `move_to` moves it (a folder that is not there is created);
  that is written in the flow file, so it needs no approval. A run that
  cannot start leaves the mail where it is.
- One run after the other, as for folders; ⚡ *Fire now* runs the newest
  matching mail as a test, without marking or moving it.

### A folder

**A folder** is the scanner inbox or the Automator folder action: drop a
file in, a run starts with it.

- The run gets the file in its work folder, a copy or (`move: true`) the
  file itself, so the folder empties as files are done. Its name is the
  flow input `file` (another one with `input: scan`); declare it in the
  flow's `inputs`, the check says so otherwise. Tools then read it by that
  name, like a file attached in the chat.
- Filing it at the end is a `tool` step with `move_file`: `source: "{{
  inputs.file }}"`, `target_folder: "ablage/{{ steps.art.category }}"`
  (missing folders are created, nothing is overwritten). `list_files`
  gives the folders that exist, e.g. as the options of a decision.
- Only new files: those already in the folder when you switch the trigger
  on are left alone; files that arrived while VAF was not running are
  processed when it runs again. A file replaced by a new version counts as
  new.
- A file is taken once it stopped changing for a few seconds (a scan still
  being written waits); hidden files, office lock files (`~$…`) and
  unfinished downloads (`.part`, `.crdownload`) are ignored, sub-folders
  too.
- One run after the other: with ten files dropped at once, the next starts
  when the previous run ended or **waits for its review**: while you read
  one, the next runs up to its own review, so the model does not idle
  (with a fixed `session:` the next waits until the review was answered).
  The Triggers section shows how many wait. A run that cannot start (check errors)
  puts a moved file back and logs why; that file is not retried until it
  changes.
- The folder lies in the project's inbox `.forge/inbox` and is written
  relative to it: `folder: scans` watches `.forge/inbox/scans`, created
  when you switch the trigger on. Git ignores `.forge`, so scans and
  transcripts (private, and only passing through) never end up in the
  project's history. In Finder `.forge` is hidden (Cmd+Shift+. shows
  it); a scanner or a folder action is set up once anyway. ⚡ *Fire now*
  takes the oldest new file.
- **Nothing happens?** Switching on logs the full path watched and how
  many files there are left alone. A ⚡ *Fire now* without a new file
  says why: files seen (there before the switch, or done: drop a new
  one) and files `pattern` leaves out.

### Switching on, schedules, safety

- **Off until you switch it on.** The *Triggers* section of the run view
  (above *Inputs*, only for flows that have triggers) lists each trigger
  with a switch, its next time and what it did last; the switch is not in
  the file, so a flow copied or pulled from git never starts by surprise.
  ⚡ *Fire now* starts a test run with the trigger's inputs and session,
  on or off. A run a trigger starts is shown at once, with its result;
  a run you are on (running, in review) stays, and a note says so. From a terminal: [`vaf triggers`](../reference/cli.md).
  *Start* (▶) is one run and does not switch triggers on: a flow with
  triggers says so after a manual start ("1 of 1 on", "all off").
- **Schedule** is a standard cron expression (minute hour day month
  weekday; weekday 0 or 7 is Sunday, 1 Monday, names like `mon-fri` work
  too). **every** counts from the moment the trigger was switched on.
- **Only while VAF runs.** Missed times (VAF not running, the computer
  asleep): with `catch_up: last` the latest one runs when VAF runs again,
  with `none` it is logged as skipped. A time missed by less than 2
  minutes still runs, also with `none` (VAF was busy or just restarting,
  not away). For a computer where VAF is not
  running, schedule [`vaf flow run`](../reference/cli.md#scheduling) with
  cron instead.
- **One run at a time:** while the trigger's previous run is still going
  (running, paused, waiting for a review), the next time is skipped and
  logged with the reason. Triggers of a queue (folder, mail, watch, after,
  knowledge) do not wait for a review, only for a run still working.
- **Unattended approvals:** a tool that needs approval waits for you on
  the dashboard (*Waiting for you*) until `VAF_APPROVAL_TIMEOUT_SECONDS`;
  `auto_approve` on the agent lets a triggered flow send mail on its own.
- **Checked:** the consistency check reports an invalid schedule and
  inputs that do not fit the declared ones. A typo in a trigger's fields
  is an error, not ignored. Quote ids like `on`, `off`, `yes`: YAML reads
  them as true/false. A faulty trigger does not block the flow: it still
  runs by hand and by its other triggers; the faulty one's fires fail
  with the reason.
- **Where it shows:** the dashboard's *Triggers* lists the switched-on
  triggers of all flows (what each watches, its next time or last fire,
  files or mails waiting, a problem in red; a click opens the flow with
  its Triggers panel); every run a trigger started is in *Runs and chats*
  like any other. Changes to the file apply within half a minute.
- **Once per time, even with two VAFs:** a run is recorded under its
  planned time in the project database before it starts; a second VAF on
  the same project (or a `vaf` process) sees the record and skips it.

Typing `/flow` in the chat to start a flow is planned as a chat command
(roadmap D5); a model is not needed for that either
in the [triggers roadmap](../plans/triggers_roadmap.md).

## Under the hood

- Schemas: `src/visual_agent_forge/schemas/flows.py` (definitions, inputs,
  `validate_form_values`) and `flow_runs.py` (run state, stream events).
- Engine: `backend/services/flows/` — `flow_executor_service.py`, one handler
  per step type in `step_handlers/`, `flow_run_manager.py` (start, resume,
  restart, input, persistence), `flow_check_service.py`.
- Triggers: `trigger_schedule.py` (cron and interval arithmetic from
  APScheduler's triggers; weekdays counted like cron), `trigger_service.py`
  (a task per switched-on trigger, rescans the flow files every 30 s),
  `trigger_store.py` (tables `trigger_states` and `trigger_fires`; the
  unique planned time is the fire key; `trigger_seen` for the files of
  folder triggers), `trigger_folder.py` (which files, when ready, into the
  run), `trigger_mail.py` (new mails by UID, the cursor
  `UIDVALIDITY:last UID` in `trigger_states.cursor`, fields and
  attachments; the IMAP connection of `imap_tool.py`), `trigger_watch.py`
  (the probe through `ToolExecutor`, `when`/`items`/`once_per` with the
  flows' sandboxed Jinja; a changed result is claimed by swapping the
  cursor, its fingerprint), `trigger_webhook.py` (token, body, signature,
  rate limit, the access log mask) and the endpoint
  `backend/api/v1/endpoints/hooks.py`, the only route without the project
  key (`tests/test_api_review.py` lists it). 'after' triggers read ended
  runs with `flow_run_repository.ended_since`; a run's `chain` (in
  `FlowRunState` and `FlowRunRequest`) is the loop guard. Knowledge
  triggers read the index's `knowledge_files` (`trigger_knowledge.py`). API: `GET /api/v1/flows/{id}/triggers`,
  `PUT …/triggers/{trigger}` (on/off), `POST …/triggers/{trigger}/fire`
  (`schemas/triggers.py`). Tests: `tests/test_triggers.py`.
- UI: `frontend/components/flow_ui/` — run view (`flow_ui.py`, `step_card.py`,
  `trigger_panel.py`),
  editor (`flow_editor.py`, `flow_editor_model.py`).
- Plans: [`docs/plans/flows_roadmap.md`](../plans/flows_roadmap.md).
