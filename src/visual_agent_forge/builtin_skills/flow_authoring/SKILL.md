---
name: flow_authoring
description: >-
  How to write a Visual Agent Forge flow file (flows/<name>.md): inputs,
  steps (agent, tool, script, hitl review, condition, decision, loop,
  sub-flow), templates, the result and triggers, and the output format the
  Flows editor takes over. Load it when the user asks you to create or
  change a flow, or to turn work they did in the chat into one.
version: "1.0.0"
tags: [flows, authoring]
tools: [check_flow_draft]
---
# Writing a VAF flow

A flow is a file `flows/<name>.md`: YAML frontmatter with the steps, then
Markdown documentation and inline Python scripts. It fixes the order of the
work; agents think inside their steps; people review where you put a
`hitl` step. The full reference is the page `concepts/flows.md` of the
skill `vaf_help` (load it with `load_skill_resource` when you need a
detail this page does not have).

## Design first

1. Find the fixed parts: what is the same every time (the order, the
   tools, the checks) belongs in steps; what changes belongs in `inputs`.
2. Use a model only where judgment is needed. Fetching, sending, moving,
   rendering are **tool steps** (no model, no tokens); arithmetic and
   reshaping are **script steps** or Jinja filters.
3. Put a **review step** (`hitl`) before anything that leaves the computer
   or cannot be undone (sending mail, deleting, posting), and give the tool
   step after it `approve: true`.
4. Keep it short: 3-7 top-level steps. Small steps with one job each are
   easier for local models and easier to restart.

## Frontmatter

```yaml
---
name: Answer an email
description: An agent drafts a reply, you check it, the flow sends it.
session_history: false             # true: agent steps see the session's chat
inputs:                            # the start form
  - name: email
    type: text                     # text, textarea, number, bool, choice (with options), list
    label: Which email
    description: A search like FROM "anna@example.com", or an email ID
  - name: intent
    type: textarea
    label: What should the reply say?
    default: Thank them and confirm.
output: route                      # optional: the top-level step whose result is the run's result
steps:
  - id: draft                      # agent: an agent runs a task
    type: agent
    agent_id: email_manager
    task_id: draft_reply
    inputs:                        # the task's input_variables
      email: "{{ inputs.email }}"
      intent: "{{ inputs.intent }}"
  - id: review                     # hitl: the run waits for a person
    type: hitl
    message: "Reply to **{{ steps.draft.sender }}**: check it before it is sent."
    form:
      - name: body
        type: textarea
        default: "{{ steps.draft.body }}"   # the reviewer edits the draft
      - name: decision
        type: buttons              # review forms only: one button per option, the click sends
        options: [send, discard]
  - id: route                      # condition: then / else branches
    type: condition
    condition: "steps.review.decision == 'send'"
    then:
      - id: send                   # tool: one tool call, no model
        type: tool
        tool: smtp_send_email
        approve: true              # the review above is the approval
        inputs:
          to_addresses: "{{ steps.draft.to }}"
          subject: "Re: {{ steps.draft.subject }}"
          body: "{{ steps.review.body }}"
---
```

## Step types

| Type | Required fields | Result `{{ steps.<id> }}` |
|---|---|---|
| `agent` | `agent_id`, `task_id`, `inputs` for the task's variables | The answer; an object when the task has an `output_schema` |
| `tool` | `tool`, `inputs` = its arguments; `approve: true` for tools that need approval | The tool's data (e.g. `imap_read_emails` → `{emails: [...]}`) |
| `script` | `script` = an inline function name, `execution_mode: python`, `inputs` = its arguments | The function's return value |
| `hitl` | `message` (Markdown); optional `show` (what to review) and `form` (fields like `inputs`) | The answered form fields |
| `condition` | `condition` (an expression), `then` and/or `else` (steps) | The result of the branch that ran |
| `decision` | `state`, `questions` (`choice` with `criteria`, `yes_no`, `score`) | Per question: `choice`/`yes`/`score` with `probability`, `confidence` |
| `loop` | `over: "{{ steps.x.items }}"`, `item_var`, `steps` (or `flow_ref`); optional `concurrency`, `on_error: continue` | A list of the iteration results |
| `flow` | `flow_ref` (another flow's file name), `inputs` | The sub-flow's result |

- Every step has a unique `id` (lower case, underscores).
- `agent_id` and `task_id` are file names without `.md`, also for files
  in sub-folders (`tasks/hr/check.md` is `task_id: check`). Use agents and
  tasks the user names. Otherwise, in the example project: `vaf_default`
  (everyday tools), `data_extractor` (no tools: text in, data out),
  `text_summarizer` (no tools: summarizes the text it gets),
  `email_manager` (mail). An agent step always needs a task; if no task
  fits, write it (see "Output format").
- A task with `output_format: json` and an `output_schema` gives the next
  steps fields to use (`steps.draft.body`); prefer it whenever a later step
  reads the answer.
- Tools: use only tool names from the tool reference (`reference/tools.md`
  of `vaf_help`), with the argument names written there. Not in flows:
  `load_skill_profile`, `load_skill_resource`, `run_sub_agent`,
  `start_flow` (use an agent or flow step instead).
- A decision step needs a System One model (Ollama v0.35+); use it only
  when the user wants routing by probability, else an agent step with a
  JSON task and a condition.

## Templates

Values in `inputs`, `over`, `condition`, `message`, `show` and form
`default`s are Jinja:

- `{{ inputs.topic }}`: a flow input · `{{ steps.draft.body }}`: an
  earlier result · inside a loop: the `item_var` and `loop.index`.
- A value that is one expression keeps its type: `"{{ steps.mails.emails }}"`
  is a list. Quote every value that starts with `{{`.
- Conditions are expressions without braces: `steps.review.decision == 'send'`.
- Only earlier steps and declared inputs exist; unknown names are errors.
- Small glue without a script: `{{ x | map(attribute='id') | list }}`,
  `{{ 'Rechnung' if inputs.lang == 'de' else 'Invoice' }}`.

## Inline scripts

A script step names a function in a ```` ```python ```` block of the
file's body; its `inputs` are the arguments, the return value is the
result:

````markdown
```python
def total(items):
    return sum(item["amount"] for item in items)
```
````

## Triggers (only when asked)

A flow can start itself; add `triggers:` to the frontmatter only when the
user wants that, with the inputs each run gets:

```yaml
triggers:
  - schedule: "0 7 * * 1"          # cron: Mondays at 7:00
    inputs: {topic: weekly}
  - folder: inbox/scans            # a run per new file
    pattern: "*.pdf"
  - mail: VAF/Invoices             # a run per mail moved into this folder
```

Other kinds (`every`, `watch`, `webhook`, `after`, `knowledge`) are on the
page `concepts/flows.md`; triggers are switched on in the Flows view.

## Output format for the Flows editor

Answer with the **complete** flow file in one fenced block with four
backticks (the file's own ```` ```python ```` blocks stay inside):

`````markdown
````markdown
---
name: ...
inputs: [...]
steps: [...]
---
# The flow's name

What it does, step by step, in a few lines.
````
`````

If the flow needs a new task, give the task file in a second block of
its own, after the flow (see the task authoring skill). The chat offers
each file to its editor; nothing is saved until the user clicks Save, and
the editor's check shows what is still wrong. Explain the flow in two or
three sentences outside the blocks: what it asks for, where it waits for
the user, what it changes.

## Check before you answer

Before you give a flow to the user, check it with `check_flow_draft`
(the complete file; `new_tasks` the ids of task files your answer brings
along). Fix every error it reports and check again, at most three times:

- a name it does not know: take the one it suggests or one of the names
  it lists; never invent one;
- a task variable that is not mapped: add it to the step's `inputs`;
- a step that is not available: refer only to steps before this one in
  the same or an enclosing block.

Warnings are hints: fix them when the fix is clear. When it reports the
same problems twice, or problems you cannot fix (a missing agent, a tool
VAF does not have), stop and answer with the flow, naming those problems
in your explanation. When the user sends you the check's problems, fix
them the same way.

## From a chat to a flow

When the user wants work they just did in the chat as a flow:

1. List the steps that mattered, in order; leave out detours, errors and
   questions.
2. Each tool call whose arguments were clear becomes a `tool` step; work
   that needed judgment (reading, writing, choosing) an `agent` step with
   a task; each point where the user checked or corrected something a
   `hitl` step.
3. Values the user typed (a file, a name, an amount) become `inputs`;
   values an earlier step produced become `{{ steps.<id>... }}`.
4. Write the flow, then name the inputs and review points in your
   explanation so the user can check them.
