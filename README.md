# Visual Agent Forge

**Put your Ollama models to work.** Turn local LLMs into reliable agents that read your mail, process spreadsheets, search documents, write invoices and letters, and draft replies, completely on your own machine.

Organize work into repeatable, traceable flows. **Nothing sensitive happens without your explicit OK.**

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

You've pulled great local models. Chatting in Open WebUI is nice, but repetitive work stays the same: client reports, tender proposals, invoices, or sifting through a busy inbox.

**Visual Agent Forge (VAF)** upgrades your local setup from simple chats to **agents, tasks and structured flows** running on [Ollama](https://ollama.com/). It comes with 44 built-in tools, a local knowledge base, PDF document generation from templates (invoices, letters, CVs, charts), and a UI to build, run and supervise your agents. VAF doesn't replace your chat UI: Open WebUI is fantastic for **chatting** with your models; VAF adds what comes next, **putting them to work**.

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*Human in the loop: an agent drafts an email and waits for your approval. You see recipient, subject, attachments and text before deciding.*

---

## Quickstart

You need [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/), which installs VAF together with its own Python.

#### macOS / Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh        # uv, if you don't have it; then open a new terminal
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

#### Windows (PowerShell)

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # uv, if you don't have it; then open a new terminal
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

The **first start** asks which models to use: it lists what you already have in Ollama, suggests the defaults and pulls what is missing:

- `gemma4:12b` for chat, tool calling and images, small enough for a local GPU,
- `qwen3-embedding:4b` for the local knowledge base.

Then open **http://localhost:8000**. The next starts go straight there.

**Update** to the latest version, on every system:

```bash
uv tool upgrade visual-agent-forge
```

**From source**, for development:

```bash
git clone https://github.com/apfelmaennchen/VisualAgentForge.git
cd VisualAgentForge
uv sync
uv run visual-agent-forge
```

---

## Your first run

Fifteen minutes from nothing to your first PDF invoice. The first answer of each model takes a moment while Ollama loads it.

**1. Create a project.** Click **➕** next to the project selector and give it a name. A project is a folder (`~/VisualAgentForge/projects/<name>/`) with its own git history, and it comes with example agents, tasks, skills and flows to learn from.

**2. Say hello to Rufus.** Click **Rufus** at the top of the sidebar. He is your companion: tell him your name and what you work on, and he remembers it in the next conversation too (ask him what he knows about you). For heavier jobs he hands work to specialised agents, e.g. mail or documents.

**3. Write an invoice.** Open **Flows**, choose **Write an invoice**, and fill in the form:

- a recipient, and the items the way you would say them: `6h consulting at 95 €`, `travel costs flat 64.50`;
- press ▶. A small model turns your lines into items; the run stops and shows them as a table for you to check;
- choose *create*: the PDF appears under **Documents** in the result on the right. Click it for the preview.

This is VAF in a nutshell: the model does the fuzzy part (reading your lines), a template does the exact part (sums, VAT, dates, layout), and you decide in between. Put your own name, address and bank details into the flow's input defaults once (*Edit › Flow inputs*). *Language* `de` writes the invoice in German.

**4. Ask your documents.** Open **Knowledge**, upload a PDF or Word file and update the index (🔍). Then ask Rufus about it, or run the flow **Summarize a document**: it reads the file part by part and writes a summary of each part plus an overview.

**5. Plan a weekend.** Run **Weekend trip planner** with two or three places near you: an agent checks route and weather for each (OpenStreetMap, Open-Meteo, no API keys), a script ranks them, you pick one, and the weather decides whether the day plan is for indoors or outdoors. Open the steps to see how loops, a script, a review and a condition work together.

**6. Build your own agent.** Open **Agents**, switch to *Edit* and describe what you need ("an agent that reads a CSV of orders and answers questions about them"). The built-in assistant writes the agent file; **→ Agent inspector** takes it over, **Save** creates it. Tasks and skills work the same way.

**7. Connect your mail** (optional). Put your IMAP and SMTP settings into the project's `.env` (see below). Then try **Sort the inbox** and **Answer an email**: suggestions come as a table, every mail that would be sent waits for your approval.

Everything you created is a Markdown file in the project folder: read it, diff it, roll it back with git.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A flow run: an agent does research, a review step waits for your decision, a condition picks the next step.*

---

## What you get

- **Your models, your rules.** Pick the model per agent: a small, fast one for triage, a larger one for writing, a vision model for scans. Custom `num_ctx`, and Ollama on another machine via `OLLAMA_HOST`.
- **44 tools.** Mail (IMAP/SMTP), CSV/Excel spreadsheets, PDFs, OCR, documents as PDF with Typst (invoices, CVs, letters, charts), web search and scraping, REST APIs, OpenStreetMap, local knowledge search, sub-agents, starting flows from the chat. You choose which tools each agent gets.
- **Human-in-the-loop safety.** Sending or deleting mail and API calls that change something (anything but GET) wait for your approval, showing the exact arguments. Add any other tool per agent.
- **Flows without code.** Combine agents with tool steps, loops, conditions, sub-flows and review steps in a visual editor. Tools hand flows their results as data, and review steps show them as tables. Pause, step through, or restart a run at any step.
- **Slim agents, skills on demand.** An agent loads the instructions it needs (a skill) when a job calls for it, which keeps small models focused. Delegation to other agents goes through skills too.
- **Git-friendly plain text.** Agents, tasks, skills and flows are Markdown files with YAML frontmatter in a per-project git repository.
- **Offline knowledge base.** PDFs (with local OCR), texts, presentations and spreadsheets (Microsoft Office and OpenDocument), web pages, e-books and Markdown in `knowledge/`, hybrid search (vectors + full text), all local.
- **Complete audit trail.** Every run records prompts, thinking, tool calls, models, tokens and timing.

---

## Configuration

**Models.** The defaults work on a single local GPU. What works well:

- `gemma4:12b` (default): a good all-rounder for agents with tools and for images.
- `gemma4:26b`: noticeably better writing and summaries; worth it for Rufus and for letters if your GPU has room.
- Small models do best with slim agents and one skill at a time; let flows do the exact parts with tool steps.
- No GPU? Ollama cloud models (names ending in `-cloud`, after `ollama signin`) work too; a project allows them with `ALLOW_CLOUD_MODELS=true` in its `.env`, because prompts then leave your machine.

Change the defaults with `vaf setup --models`, or `VAF_DEFAULT_MODEL` / `VAF_DEFAULT_VISION_MODEL` in `~/VisualAgentForge/.env`. A single agent gets its own model in its file or in the inspector.

**Secrets belong in `.env`, never in agent files.** Each project has a `.env.example` listing every setting; copy what you need into `.env` next to it:

```ini
IMAP_SERVER=imap.example.com
IMAP_USER=me@example.com
IMAP_PASSWORD=app-password
SMTP_SERVER=smtp.example.com
SMTP_USER=me@example.com
SMTP_PASSWORD=app-password
```

The `.env` stays out of git, and agents never see its values: tools read them when they run. Settings used by all projects can go into `~/VisualAgentForge/.env`. App settings (models, Ollama host, the data folder) are `VAF_*` variables there; see the [configuration reference](docs/reference/configuration.md).

VAF runs on Windows, macOS and Linux; the test suite runs on all three with every change.

---

## Documentation

The guides are in [`docs/`](docs/README.md), and VAF knows them too: its built-in help skill answers questions about VAF from the same pages.

- [Getting started](docs/getting-started.md)
- [Agents](docs/concepts/agents.md), [tasks](docs/concepts/tasks.md) and [skills](docs/concepts/skills.md)
- [Flows](docs/concepts/flows.md): steps, review, templates, running from cron
- [Tools and approvals](docs/concepts/tools.md), [tool reference](docs/reference/tools.md)
- [Knowledge base](docs/concepts/knowledge.md)
- [CLI](docs/reference/cli.md) (`vaf flow run`, scheduled runs) and [configuration](docs/reference/configuration.md)

---

## License

Copyright (C) 2026 Stefan Förster.

Distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**. See [`LICENSE.txt`](LICENSE.txt) for details.
