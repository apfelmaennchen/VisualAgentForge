# Visual Agent Forge

**Put your local AI models to work.** Visual Agent Forge (VAF) is a file-based agent workbench and process engine for [Ollama](https://ollama.com/). It turns local LLMs into reliable helpers that sort your inbox, process documents, write invoices and run multi-step workflows, entirely on your own hardware.

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*You stay in control: an agent has drafted an email and waits for your approval before sending it.*

---

## What is VAF?

VAF is to local AI agents what an IDE is to software development: **not a drag-and-drop prototyping tool, but a workbench for real work**. It combines autonomous agents with deterministic workflow steps, lets you inspect everything they do, and asks you before anything sensitive happens.

Everything you build in VAF is stored as readable **Markdown and YAML files** in your project folder. Keep your agents, tasks, skills and flows in git, version them like code, and own your setup completely.

---

## ✨ Key features

- 🔒 **Local and private:** Runs on Ollama and your own file system. Your data stays on your machine unless you allow a cloud model or a tool that goes online.
- 📂 **Files first:** Agents, tasks, skills and flows are plain Markdown and YAML files in a git repository. No lock-in; run history and the knowledge index live in a local SQLite file inside the project.
- ⚡ **Hybrid flows:** Combine agent reasoning with tool steps that need no model (zero tokens), Python scripts, and fast System One decision steps (`choice`, `yes_no`, `score`).
- 🛑 **Human in the loop:** Sensitive tools (sending mail, deleting files, calling outside services) stop and show an approval card with the exact arguments. Flows can pause for your review.
- 📚 **Local knowledge base:** Hybrid search over your documents: `sqlite-vec` embeddings plus trigram BM25 full-text search, optionally reranked (chat model, System One or a dedicated reranker model).
- 🔄 **Triggers:** Flows start on a schedule, for files dropped into a folder, for new mail (IMAP), from a webhook, or when the knowledge base is reindexed.
- 🚀 **Made for Ollama:** The history goes back to the model as it saw it, so Ollama's prompt cache is reused; one context size for all agents avoids model reloads; `vaf bench` measures which model suits your hardware.

---

## 💡 How VAF compares

| | **Open WebUI / chat apps** | **Flowise / Langflow** | **CrewAI / LangGraph** | **Visual Agent Forge** |
| :--- | :--- | :--- | :--- | :--- |
| **Made for** | Interactive chat | Visual graph prototyping | Writing agents in Python | **File-based agent workbench and automation** |
| **Your setup lives in** | The app's database | Graph JSON in the app | Python code | **Markdown and YAML in git** |
| **How work runs** | Chat turns | Dataflow graph | Code, state machines | **Agents plus deterministic tool and script steps** |
| **Ollama** | Chat API | Through LangChain | Through LLM adapters | **Cache-friendly history, no reloads, benchmarking** |
| **Human in the loop** | You read each answer | Limited | Interrupts in code | **Approval cards and review steps in the UI** |

---

## 🚀 What you can do with it

- **Inbox triage:** Agents read new mail and suggest where it goes as a table; you review, and the moves run after your OK.
- **From notes to invoice:** Type the items as you would say them, check the table, get a PDF rendered with Typst and a drafted email.
- **Ask your documents:** Query manuals, contracts and papers; every answer names its source file and passage.
- **Automated reports:** Scheduled flows gather data, run a Python analysis and write the weekly summary every Monday morning.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A hybrid flow: an agent drafts the research, a person reviews and decides, the flow carries on.*

---

## 🛠️ Install

You need:
- [Ollama](https://ollama.com/download) running on your machine
- [uv](https://docs.astral.sh/uv/) (installs VAF together with its own Python)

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

On first start, VAF checks Ollama, suggests the models (`gemma4:12b` for the agents, `qwen3-embedding:4b` for the knowledge base) and downloads what is missing. Then open **http://localhost:8000**.

Update any time with `uv tool upgrade visual-agent-forge`.

## 🧭 First steps

1. **Create a project:** click ➕ next to the project selector. VAF sets up a git repository with example agents and flows.
2. **Meet Rufus:** at the top of the sidebar. He remembers you and hands bigger jobs to specialised agents.
3. **Run a flow:** *Flows* › *Write an invoice*, press ▶, review the items and open the PDF.
4. **Add documents:** *Knowledge*, upload PDFs or web pages, then ask Rufus about them.
5. **Measure your models:** `vaf bench gemma4:12b gemma4:26b` compares speed and correct tool use on your hardware.

The [getting started guide](docs/getting-started.md) walks through all of it, including mail, triggers and your own agents.

## 📖 Documentation

The full guides are in [`docs/`](docs/README.md); Rufus knows them too and answers questions about VAF.

- [Getting started](docs/getting-started.md)
- [Agents and delegation](docs/concepts/agents.md)
- [Tasks and answer formats](docs/concepts/tasks.md)
- [Skills](docs/concepts/skills.md)
- [Flows: steps, decisions and triggers](docs/concepts/flows.md)
- [Tools, safety rules and approvals](docs/concepts/tools.md)
- [Knowledge base](docs/concepts/knowledge.md), and how well its search works
- [The `vaf` command and benchmarking](docs/reference/cli.md)
- [Settings](docs/reference/configuration.md)

## 📜 License

Copyright (C) 2026 Stefan Förster. Distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**; see [`LICENSE.txt`](LICENSE.txt).
