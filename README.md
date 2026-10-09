# Visual Agent Forge

**Put your local AI models to work.** Visual Agent Forge (VAF) turns the models you run with [Ollama](https://ollama.com/) into helpers that sort your mail, answer questions about your documents, write invoices and letters, and run whole workflows, entirely on your own computer.

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*An agent has drafted an email and waits: nothing is sent until you say so.*

---

## What is VAF?

Chatting with a local model is nice, but the work that repeats stays yours: the inbox, the monthly invoice, the report, the pile of PDFs. VAF lets you hand that work to your models, as **agents** (a model with a job and the tools for it) and **flows** (steps that run in order, with you checking in between).

It is a workbench, not a programming framework: you build and run everything in a web interface, and you never need to write code. Everything you create is a plain text file in your project folder, so you can read it, keep it in git and take it with you.

## ✨ Key features

- 🔒 **Private by design.** Your models, your files, your computer. Nothing leaves it unless you allow a cloud model.
- ✋ **You stay in control.** Sending a mail, deleting, calling an outside service: VAF shows you exactly what is about to happen and waits for your OK.
- 🧩 **Agents and flows without code.** Build them in the UI, or describe what you need and the built-in assistant writes them for you.
- ⏰ **Work that starts itself.** Flows run on a schedule, for every new file or mail, or when another program calls them.
- 📚 **Knows your documents.** Put PDFs, Office files and web pages into a local knowledge base; your agents find the right passage.
- 🔍 **Nothing hidden.** Every answer shows which model gave it and how; every step an agent took stays open to check.
- 📊 **Find your best setup.** Which model is fastest and most reliable on *your* computer? VAF measures it for you.

## What you can do with it

- **Sort the inbox**: suggestions as a table, you confirm what moves where.
- **Write an invoice**: type the items the way you would say them, check the table, get a PDF.
- **Ask your documents**: "When does the lease end?" with the answer and its source.
- **Summarize long documents** part by part, with an overview.
- **Plan a weekend trip**: route and weather for a few places, you pick one, the weather decides the plan.
- **Weekly reports** that write themselves every Monday morning.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A flow: an agent does research, you review it, the flow goes on.*

---

## Install

You need [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/) (it installs VAF together with its own Python).

**macOS / Linux**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh        # uv, if you don't have it; then open a new terminal
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

**Windows (PowerShell)**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # uv, if you don't have it; then open a new terminal
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

The first start suggests the models to use (`gemma4:12b` for the agents, `qwen3-embedding:4b` for the knowledge base) and downloads what is missing. Then open **http://localhost:8000**.

Update later with `uv tool upgrade visual-agent-forge`.

## Your first steps

1. **Create a project** with ➕ next to the project selector. It comes with example agents and flows.
2. **Say hello to Rufus** (top of the sidebar). He remembers you, and hands bigger jobs to specialised agents.
3. **Write an invoice**: *Flows* › *Write an invoice*, fill in the form, press ▶, check the items, get the PDF.
4. **Ask your documents**: *Knowledge*, upload a PDF, then ask Rufus about it.
5. **Build your own agent**: *Agents* › *Edit*, describe what you need, save.

The [getting started guide](docs/getting-started.md) walks through all of it, including mail, triggers and your own models.

## Which model?

The defaults run on a single graphics card or a recent Mac. With more memory, `gemma4:26b` writes better. To find what suits your computer best:

```bash
vaf bench gemma4:12b gemma4:26b
```

It runs the same agent tasks with each model and shows speed and whether the tools were used correctly. More in [choosing models](docs/getting-started.md) and [measuring models](docs/reference/cli.md#measuring-models).

---

## Documentation

The full guides are in [`docs/`](docs/README.md); Rufus knows them too and answers questions about VAF.

- [Getting started](docs/getting-started.md)
- [Agents](docs/concepts/agents.md), [tasks](docs/concepts/tasks.md), [skills](docs/concepts/skills.md)
- [Flows](docs/concepts/flows.md): steps, reviews, decisions, triggers
- [Tools and approvals](docs/concepts/tools.md)
- [Knowledge base](docs/concepts/knowledge.md), and how well its search works
- [The `vaf` command](docs/reference/cli.md) and [settings](docs/reference/configuration.md)

VAF runs on Windows, macOS and Linux; the test suite runs on all three with every change.

## License

Copyright (C) 2026 Stefan Förster. Distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**; see [`LICENSE.txt`](LICENSE.txt).
