# Visual Agent Forge

**Put your Ollama models to work.** Agents that read your mail, work through
spreadsheets, search your documents and draft the reply, all running on
your own machine. Organise the work in flows you can repeat, check and trace.
Nothing important happens without your OK.

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

You have pulled a few good models. Chatting with them is nice, but the real
work is still the same: research briefs, proposals from tenders, weekly
client reports, invoices, the inbox. Visual Agent Forge (VAF) turns that
work into **agents, tasks and flows** that run on
[Ollama](https://ollama.com/), with 39 built-in tools, a local knowledge
base and a UI to build, run and watch them.

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*The agent drafted the email and waits. You see recipient, subject,
attachment and text, and decide.*

---

## Why Ollama users like it

- **Your models, your choice.** Every agent names its own model: a small
  fast one for triage, a big one for writing, a vision model for scans.
  Model options such as `num_ctx` go in the agent file. `OLLAMA_HOST` works
  as usual, e.g. for a GPU box in the next room.
- **Tools that actually do things.** Mail (IMAP/SMTP), spreadsheets,
  PDFs, OCR, web search and scraping, REST APIs, OpenStreetMap, knowledge
  search, sub-agents: 39 tools, and every agent only gets the ones you allow.
- **Nothing leaves without your OK.** Sending an email, deleting mail or
  writing to an API waits for your approval. You see the exact arguments,
  and the decision is kept in the history.
- **Everything is a file.** Agents, tasks, skills and flows are Markdown
  files with a YAML header, in a git repository per project. Diff them,
  review them, roll them back. The UI edits the same files and keeps your
  comments.
- **Processes, not just chats.** A flow fixes the order of the work;
  agents think and act inside the steps. Loops, conditions, review steps
  where the run waits for you, and sub-flows: build a flow once, call it
  from others or once per item of a list. A failed item does not have to
  sink the whole batch (`on_error: collect`). Pause, step through, restart
  from any step.
- **Agents that know when to stop.** A tool budget per agent: when it is
  used up, the agent is told so and answers with what it has, instead of
  looping on tool calls.
- **Your documents, searchable, offline.** Drop files into `knowledge/`:
  PDFs (scans via local OCR), Word files, Markdown and text. Indexing is
  incremental and needs no download beyond your Ollama models; the
  Knowledge view shows every file's status and lets you try searches.
- **Traceable.** Every run is stored step by step: prompt, thinking, tool
  calls, model, tokens and timing. The dashboard shows what runs, what
  waits for you and which models did the work.
- **Private by default, cloud when you want it.** Ollama cloud models
  (`gpt-oss:120b-cloud` and friends) are off until a project allows them,
  and answers computed in the cloud are marked.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A flow run: the agent's draft is done, the review step waits for your
decision, and a condition picks the next step based on your answer.*

---

## Quickstart

You need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/).

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

The first start asks which models to use: it lists what you already have
in Ollama and suggests the defaults, `gemma4:12b` (chat, tool calling and
images) and `qwen3-embedding:4b` (knowledge base), and pulls what is
missing. Cloud models (`gemma4:31b-cloud`) work too. Change the choice
later with `vaf setup --models`; the UI shows missing models with a *Pull*
button.

Open **http://localhost:8000** and create a project (➕ next to the project
selector). It comes with example agents, tasks, skills and flows, ready to
chat. The example agents say `model: default` (or `default-vision`), so
they use the models you chose; pick another model per agent in the
inspector (models that are not installed are marked red).

Update with `uv tool upgrade visual-agent-forge`. To work on VAF itself:

```bash
git clone https://github.com/apfelmaennchen/VisualAgentForge.git
cd VisualAgentForge && uv sync && uv run visual-agent-forge
```

**Model tips.** The default `gemma4:12b` is one model for chat, tool calls
and images, tested for consistent tool calls and small enough for a local
GPU. Faster: `bvassie/gemma4:12b-it-qat-mtp` (quantization-aware, with
multi-token prediction) — `ollama pull` it and set
`VAF_DEFAULT_MODEL=bvassie/gemma4:12b-it-qat-mtp`. Agents need a model with
tool calling. Give them context:
tool results (a spreadsheet, a PDF) fill it quickly, so raise `num_ctx` in
the agent's `options`. The telemetry panel under each answer shows how full
the context window was.

---

## The building blocks

An **agent** is a Markdown file: model, options, allowed tools and skills in
the header, the system prompt below.

```yaml
---
name: mail_assistant
model: gemma4:12b
max_tool_turns: 10          # tool rounds; then it answers with what it has
tools: [imap_read_emails, smtp_send_email, knowledge_search]
skills: [offer_writing]
options:
  num_ctx: 32768
---
You answer customer mails. Look up prices and terms in the knowledge base.
```

| Building block | What it is |
|---|---|
| **Agents** `agents/*.md` | Model, options, system prompt, allowed tools and skills |
| **Tasks** `tasks/*.md` | A prompt template with input variables, optional JSON schema for structured output |
| **Skills** `skills/*/SKILL.md` | Know-how an agent loads when needed, e.g. "how to analyse a spreadsheet" |
| **Flows** `flows/*.md` | Agent, script, loop, condition, review and sub-flow steps; card editor and live run view |
| **Knowledge** `knowledge/` | Drop in files; VAF converts, chunks and indexes them for hybrid search (vector + full text), per sub-folder |
| **Sub-agents** | An agent hands a self-contained job to another agent, e.g. a vision model for a scan |

A flow is a Markdown file too:

```yaml
---
name: Research with review
steps:
  - id: draft
    type: agent
    agent_id: default_agent
    task_id: websearch_task
    inputs:
      topic: "{{ inputs.topic }}"
  - id: review                     # the run waits for your answer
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
      - id: summary
        type: agent
        agent_id: default_agent
        task_id: summarize_task
        inputs:
          research_data: "{{ steps.draft }}"
---
```

Flows build on each other: a `flow` step runs another flow with its
declared inputs, and a loop runs a flow once per item:

```yaml
  - id: offers
    type: loop
    over: "{{ steps.leads }}"
    item_var: customer
    flow_ref: write_offer          # the flow above, once per customer
    on_error: collect              # a failed offer is reported, the others go on
```

Before a run starts, a check catches wrong agent, task and flow names and
unmapped variables, so no LLM time is wasted on a flow that would fail at
step 5.

### Tools

| Area | What agents can do |
|---|---|
| Mail | Search, read, flag, move, delete and file emails (IMAP), manage folders, save attachments, send mail (SMTP) |
| Spreadsheets | Analyse, search and compare CSV/XLSX/ODS, add columns, append rows, update cells in batches |
| Documents | Analyse PDFs, OCR images, download files |
| Knowledge | Browse folders, hybrid search, fetch chunks with their context |
| Web | Web search, read pages, LinkedIn X-ray search, REST API requests |
| Places | OpenStreetMap geocoding and route planning |
| Helpers | Sub-agents, skills, memory across sessions, calculator, date and time |

Safety rules apply to every tool: files only inside the project's work
folders, web tools reach public hosts only (not your router, not
`localhost`), API keys are only sent to the hosts you bind them to.

### Run flows from cron

The `vaf` command runs flows without the UI, in the same projects and with
the same run history:

```bash
vaf flow list                                      # flows and their declared inputs
vaf flow check weekly_report -i client=miller      # consistency check, no LLM time
vaf flow run weekly_report -i client=miller        # run and wait; prints a report
vaf flow runs --status failed                      # what went wrong lately
vaf knowledge reindex --folder contracts           # refresh the knowledge index
```

```cron
# every Monday 7:00: exit code 0 ok, 1 failed, 2 not started, 3 waits for input
0 7 * * 1  vaf flow run weekly_report -i client=miller --session weekly-miller
```

A run that reaches a review step stops and waits in the UI. Sensitive tools
need a person: in a terminal `vaf` asks, under cron they are rejected unless
the agent lists them in `auto_approve`.

---

## Projects and configuration

Each project is a folder in `~/VisualAgentForge/projects/` and a git
repository:

```text
<project>/
├── agents/  tasks/  skills/  flows/   # your definitions (in git)
├── knowledge/                         # files for the knowledge base
├── .env                               # secrets: mail accounts, API keys (never in git)
├── .env.example                       # every setting the tools read, with examples
└── .forge/                            # runtime state (not in git)
    ├── db/forge.db                    #   sessions, runs, knowledge index
    └── workbench/                     #   working files of sessions and runs
```

- **Project settings** go into the project's `.env`; `.env.example` lists
  all of them (IMAP, SMTP, API keys, `ALLOW_CLOUD_MODELS`,
  `ALLOW_PRIVATE_HOSTS`). Settings shared by all projects can live in
  `~/VisualAgentForge/.env`.
- **App settings** are `VAF_*` variables there or in the shell, e.g.
  `VAF_DEFAULT_MODEL` or `VAF_APPROVAL_TIMEOUT_SECONDS`; all of them with
  their defaults are in [`config.py`](src/visual_agent_forge/config.py).

**Cloud models for heavy lifting.** After `ollama signin`, set
`ALLOW_CLOUD_MODELS=true` in a project's `.env`. A good pattern: keep your
main agent local and let it hand one prompt to a cloud agent via
`run_sub_agent`, so only that prompt leaves your machine.

---

## How it compares

| | Open WebUI | crewAI | OpenClaw | **Visual Agent Forge** |
|---|---|---|---|---|
| Built for | Chatting with your models, alone or as a team | Python developers | Personal assistant | Freelancers and small teams |
| You define work in | Chats, prompts, plugins | Code | Chat, the agent decides | Markdown files + visual editor |
| Runs | Ollama and OpenAI-compatible APIs, as a multi-user server | Cloud LLMs by default | Locally, autonomously | Locally on Ollama, as explicit flows |
| Human in the loop | Chat | In code | Chat | Approval gate + review steps in flows |
| Knowledge base | Built in, documents per chat or collection | Bring your own | Memory files | Built in, over your folders |
| Audit trail | Chat history | Limited | Limited | Every step stored, definitions in git |

In short: Open WebUI is the better app for *talking* to your models; VAF is
for *putting them to work*: agents with tools that act on your mail and
files, only after your OK, in steps you can repeat and trace. Many will use
both.

---

## Documentation

[`docs/`](docs/README.md): [getting started](docs/getting-started.md),
[agents](docs/concepts/agents.md), [tasks](docs/concepts/tasks.md),
[skills](docs/concepts/skills.md), [flows](docs/concepts/flows.md),
[knowledge](docs/concepts/knowledge.md),
[tools and approvals](docs/concepts/tools.md),
[the `vaf` command](docs/reference/cli.md),
[configuration](docs/reference/configuration.md), and what changed recently.
The same pages are built into VAF: agents can look things up in them
(skill `vaf_help`), e.g. when you ask the assistant how to write a flow.

---

## Status and roadmap

VAF is young (0.x), moves fast and runs stable in daily use. Coming next:
a full audit trail (which file versions, knowledge and tool calls led to a
result), editing a failed step's inputs and retrying it, and flows that an
agent drafts and you review before they run. See
[`docs/plans/roadmap.md`](docs/plans/roadmap.md).

**Under the hood:** FastAPI backend and NiceGUI frontend in one process,
talking over a versioned REST + SSE API (docs at
http://localhost:8000/docs). A ReAct orchestrator streams thinking, tool
calls and results live; SQLite (with sqlite-vec) stores runtime state and
the knowledge index.

## License

Copyright (C) 2026 Stefan Förster.

GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later), see
[`LICENSE.txt`](LICENSE.txt). In short: you may use, change and share VAF.
If you pass it on, or let others use a changed version over a network, you
make its source available to them under the same licence. VAF's PDF
support (PyMuPDF) is licensed under the AGPL as well.
