# Visual Agent Forge

**Your AI co-worker for repeatable knowledge work. It runs on your own machine, keeps every step on record and stores all its settings as plain files.**

Research briefs, proposals from tenders, weekly client reports, invoice and
mail processing: most small teams still do this by hand with Excel and email.
You could hand it to a cloud agent, but then client data leaves the building
and nobody can say afterwards how a result was produced.

Visual Agent Forge (VAF) turns that work into **agents, tasks and flows** that
run locally on [Ollama](https://ollama.com/). You can read, change, repeat and
trace them.

---

## Why VAF

- **Private by default.** Models run locally via Ollama. Documents, mails and
  client data stay on your machine.
- **Everything is a file.** Agents, tasks, skills and flows are Markdown files
  with a YAML header, and every project is a git repository. Diff them, review
  them, roll them back, share them. The UI edits the same files and keeps your
  comments.
- **Traceable results.** Every run is stored step by step: the prompt, the tool
  calls, the model, tokens and timing. Next to the git history of the files
  that defined it, you can show how a result came about.
- **Processes you control.** A flow fixes the order of the work; agents think
  and act *inside* the steps. You can step through a run, pause, resume or
  restart it from any step, add review steps where the run waits for you,
  and a check catches wrong variable mappings *before* expensive LLM time is
  spent.
- **Nothing leaves without your OK.** Sensitive actions (sending an email,
  deleting mail, writing to an API) wait for your approval, in the chat and
  in flows, and the decision is kept in the session history.
- **Batteries included.** 36 ready-to-use tools, a local knowledge base and
  sub-agents, so you can start right away.

| | crewAI | OpenClaw | **Visual Agent Forge** |
|---|---|---|---|
| Built for | Python developers | Personal assistant | Freelancers and small teams |
| You define work in | Code | Chat, the agent decides | Markdown files + visual editor |
| Runs | Cloud LLMs by default | Locally, autonomously | Locally, as explicit flows |
| Knowledge base | Bring your own | Memory files | Built-in, over your folders |
| Audit trail | Limited | Limited | Built in: runs + git history |

---

## What's inside

**Agents** (`agents/*.md`): model, system prompt, allowed tools and skills,
model options. Each agent can have its own model.

**Tasks** (`tasks/*.md`): a prompt template with input variables and an
optional JSON schema for structured output.

**Skills** (`skills/*/SKILL.md`): domain know-how an agent loads when needed,
e.g. "how to analyse a spreadsheet" or "when to use OCR and when a vision
sub-agent".

**Flows** (`flows/*.md`): agent, script, loop and condition steps chained into
a process, plus human review steps where the run waits for your answer. With
live run view, sessions and a card editor that writes back to the `.md` file.

**Knowledge** (`knowledge/`): drop files into folders. VAF converts them with
markitdown, chunks them and indexes them in SQLite (sqlite-vec). Agents search
them with hybrid search (vector + full text) scoped to sub-folders.

**Tools**: 36 built in. Each agent gets only the tools you allow.

| Area | What agents can do |
|---|---|
| Mail | Read, flag, move, delete and file emails (IMAP), list and create folders, download attachments, send mail (SMTP) |
| Spreadsheets | Analyse, search and compare CSV/XLSX/ODS files, add columns, append rows, update cells in batches |
| Documents | Analyse PDFs, OCR images, download files |
| Knowledge | Browse the knowledge folders, hybrid search, fetch chunks with their surrounding context |
| Web | Web search, scrape pages, LinkedIn X-ray search, generic API requests |
| Places | OpenStreetMap geocoding and route planning |
| Agent helpers | Run sub-agents, load skills and their resources, remember facts across sessions, calculator, date and time |

A flow looks like this:

```yaml
---
name: Parallel Topic Research
steps:
  - id: generate_topics
    type: script
    script: get_topics          # inline Python in the same file
  - id: research_loop
    type: loop
    over: "{{ steps.generate_topics }}"
    item_var: topic
    steps:
      - id: websearch
        type: agent
        agent_id: default_agent
        task_id: websearch_task
        inputs:
          topic: "{{ topic }}"
  - id: summarize
    type: agent
    agent_id: default_agent
    task_id: summarize_task
    inputs:
      research_data: "{{ steps.research_loop }}"
---
```

---

## Quickstart

You need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/).

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git

ollama pull qwen3.5:9b            # default chat model
ollama pull qwen3-embedding:4b    # default embedding model for the knowledge base

visual-agent-forge
```

Update later with `uv tool upgrade visual-agent-forge`.

To work on VAF itself, run it from a clone instead:

```bash
git clone https://github.com/apfelmaennchen/VisualAgentForge.git
cd VisualAgentForge
uv sync
uv run visual-agent-forge
```

Open **http://localhost:8000** and create a project (➕ next to the project
selector in the sidebar). It comes with example agents, tasks, skills and
flows. The REST API is documented at http://localhost:8000/docs.

Every project has its own API key. The backend keeps only a hash of it
(`~/VisualAgentForge/projects.json`); the UI keeps the keys of your projects
in `~/VisualAgentForge/project_keys.json`, readable by your user only.
Projects live in `~/VisualAgentForge/projects/<slug>/`:

```text
<slug>/
├── agents/  tasks/  skills/  flows/   # your definitions (git-tracked)
├── knowledge/                         # files for the knowledge base
├── workbench/                         # working files of sessions and runs
├── .env                               # project secrets, never in git
├── .env.example                       # every setting the tools read, with examples
└── .forge/db/forge.db                 # sessions, runs, knowledge index
```

**Configuration** has two levels:

- **Project settings** (mail accounts, API keys, rules such as cloud models
  or local hosts) go into the project's `.env`. `.env.example` lists all of
  them. Settings shared by all projects can go into
  `~/VisualAgentForge/.env`; the project's `.env` wins.
- **App settings** are `VAF_*` variables in `~/VisualAgentForge/.env` or the
  shell, e.g. `VAF_DEFAULT_MODEL=qwen3.5:9b`, `VAF_DIR` (data folder),
  `VAF_APPROVAL_TIMEOUT_SECONDS`. Ollama is found via `OLLAMA_HOST`, as
  for the `ollama` command. All app settings with their defaults are in
  [`config.py`](src/visual_agent_forge/config.py).

**Optional: Ollama cloud models for heavy lifting.** After `ollama signin`,
an agent can use a cloud model (`model: gpt-oss:120b-cloud`). Cloud models are
off by default; a project allows them with `ALLOW_CLOUD_MODELS=true` in its
`.env`. Answers computed in the cloud are marked in the chat and the flow run
view. A good pattern: keep your main agent local and let it hand one prompt to
a cloud agent via `run_sub_agent`, so only that prompt leaves your machine.

---

## Status and roadmap

VAF is in active development (0.x). Coming next: declared flow inputs, a
CLI to run flows from cron, a dashboard for jobs and runs, a UI for the
knowledge base and a full audit trail. See
[`docs/plans/roadmap.md`](docs/plans/roadmap.md).

**Under the hood:** FastAPI backend and NiceGUI frontend in one process,
talking over a versioned REST + SSE API. The ReAct orchestrator streams
thinking, tool calls and results live; SQLite stores the runtime state.

## License

MIT, see [`LICENSE.txt`](LICENSE.txt).
