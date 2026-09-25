# Visual Agent Forge

**Put your Ollama models to work.** Turn local LLMs into reliable agents that read your mail, process spreadsheets, search documents, and draft responses — completely on your own machine.

Organize work into repeatable, traceable flows. **Nothing sensitive happens without your explicit OK.**

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

You've pulled great local models. Chatting in Open WebUI is nice, but repetitive work stays the same: client reports, tender proposals, processing invoices, or sifting through a busy inbox. 

**Visual Agent Forge (VAF)** upgrades your local setup from simple chats to **agents, tasks, and structured flows** running locally on [Ollama](https://ollama.com/). It comes packed with 39 built-in tools, a local knowledge base, and an intuitive UI to build, run, and supervise your agents.

**Try it in two commands** (you need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/)):

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

The first start asks which models to use and pulls them; then open http://localhost:8000. No GPU? Pick an Ollama cloud model like `gemma4:31b-cloud`. Details in the [Quickstart](#quickstart).

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*Human-in-the-loop: An agent drafts an email and waits for your approval. You see the recipient, subject, attachments, and body before deciding.*

---

## What you get

- **Your models, your rules.** Assign specific models per agent: a small, fast model for triage, a larger model for writing, or a vision model for document scans. Supports custom `num_ctx` settings and external hosts via `OLLAMA_HOST` (e.g., a dedicated GPU server).
- **39 Production-ready tools.** Mail (IMAP/SMTP), CSV/Excel spreadsheets, PDFs, OCR, web search & scraping, REST APIs, OpenStreetMap, local knowledge search, and sub-agents. You control exactly which tools each agent can access.
- **Human-in-the-loop safety.** Sending or deleting emails and API calls that change something (anything but GET) wait for your explicit approval by default; add any other tool per agent (`approval_required`). You see the exact arguments before anything runs.
- **Git-friendly plain text.** Agents, tasks, skills, and flows are simple Markdown files with YAML frontmatter inside a per-project Git repository. Review diffs, track history, or roll back changes seamlessly.
- **Structured processes over single chats.** Define deterministic steps with flows. Combine LLM reasoning with loops, conditions, sub-flows, and human review gates. Pause, step through, or restart runs at any step.
- **Predictable execution.** Built-in tool budgets prevent endless looping. If an agent hits its budget, it synthesizes its current results and answers gracefully.
- **Offline, privacy-first Knowledge Base.** Drop PDFs (with local OCR), Word documents, or Markdown files into `knowledge/`. Hybrid search (vectors + full-text) runs entirely locally without external downloads.
- **Complete audit trail.** Every run records prompts, thinking process, tool calls, models used, token usage, and execution timing.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*Flow runner view: An agent completes research, a review step pauses for human decision, and conditional routing determines the next step.*

---

## Quickstart

### Prerequisites
Make sure you have [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/) installed.

### 1. Install

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
```

### 2. First start

```bash
visual-agent-forge
```

The first start asks which models to use. It lists what you already have in Ollama and suggests the defaults, and pulls what is missing:

- `gemma4:12b`: chat, tool calling and images, small enough for a local GPU
- `qwen3-embedding:4b`: the local knowledge base

Cloud models (e.g. `gemma4:31b-cloud`, after `ollama signin`) work too, so you can try VAF without a GPU. Change the choice later with `vaf setup --models`.

### 3. Your first run

1. Open **http://localhost:8000** in your browser.
2. Create a project with the **➕** next to the project selector. It comes with example agents, tasks, skills and flows.
3. In the *Workbench*, pick the agent `rufus` and say hello: a chat agent that gets to know you, remembers what matters and looks up earlier conversations. `default_agent` works with all tools.
4. Under *Flows*, run the **Weekend trip planner**: an agent checks route and weather of your destinations (OpenStreetMap, Open-Meteo, no API keys), a script ranks them, you pick one in a review step, and the weather decides whether the day plan is for indoors or outdoors.

### Configuration Tips
- **Custom Default Models:** The example agents use `model: default` or `default-vision`. To change these globally, set `VAF_DEFAULT_MODEL` and `VAF_DEFAULT_VISION_MODEL` in `~/VisualAgentForge/.env`.
- **Per-Agent Models:** You can override the model for any individual agent in its Markdown header or directly via the UI inspector.
- **Updating VAF:** Run `uv tool upgrade visual-agent-forge`.
- **Runs on Windows, macOS and Linux:** the test suite runs on all three with every change.

*For local development:*
```bash
git clone https://github.com/apfelmaennchen/VisualAgentForge.git
cd VisualAgentForge && uv sync && uv run visual-agent-forge
```

---

## Architecture & Building Blocks

VAF separates agent behavior, tasks, and flow control into plain-text files:

```text
agents/*.md   -> Who does the work (Model, prompt, tools, skills, options)
tasks/*.md    -> What needs to be done (Prompt templates, input variables, JSON schemas)
skills/*.md   -> Domain knowledge loaded on demand (e.g., spreadsheet analysis guide)
flows/*.md    -> The process execution plan (Steps, conditions, human review gates)
knowledge/    -> Your local document index
```

### Example: Agent Definition (`agents/mail_assistant.md`)
```yaml
---
name: mail_assistant
model: gemma4:12b
max_tool_turns: 10
tools: [imap_read_emails, smtp_send_email, knowledge_search]
skills: [offer_writing]
options:
  num_ctx: 32768
---
You answer customer emails. Look up prices and terms in the local knowledge base.
```

### Example: Flow Definition (`flows/research_flow.md`)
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
      - id: summary
        type: agent
        agent_id: default_agent
        task_id: summarize_task
        inputs:
          research_data: "{{ steps.draft }}"
---
```

---

## CLI & Automation (Cron Jobs)

Run and monitor flows entirely headless using the `vaf` CLI:

```bash
vaf flow list                                      # List available flows
vaf flow check weekly_report -i client=miller      # Validate flow logic without spending LLM tokens
vaf flow run weekly_report -i client=miller        # Execute flow and output summary report
vaf flow runs --status failed                      # Inspect failed runs
vaf knowledge reindex --folder contracts           # Refresh vector index for a folder
```

### Example Cron Job (Linux/macOS; on Windows use the Task Scheduler)
```cron
# Run weekly report every Monday at 7:00 AM
0 7 * * 1 vaf flow run weekly_report -i client=miller --session weekly-miller
```

---

## How Visual Agent Forge Compares

| | Open WebUI | crewAI | OpenClaw | **Visual Agent Forge** |
|---|---|---|---|---|
| **Primary Focus** | Conversational chat UI | Python developer framework | Personal assistant | Local workflows & task automation |
| **Workflow Definition**| Chat prompts, plugins | Python code | Direct chat | Markdown files + Visual flow editor |
| **Runtime Environment**| Ollama / Cloud APIs | Python code / Cloud LLMs | Local / Autonomous | Local Ollama, explicit flows |
| **Human-in-the-Loop** | Manual chat interaction | Code callbacks | Chat interaction | Native approval gates & review steps |
| **Knowledge Base** | Built-in (per chat/collection) | External integrations | File memory | Built-in hybrid search over folder trees |
| **Traceability** | Chat history | Limited | Limited | Full step-by-step audit logs & Git tracking |

*In short: Open WebUI is fantastic for **chatting** with your models. Visual Agent Forge is built for **putting them to work** on complex, multi-step tasks.*

---

## Documentation & Community

Detailed guides are available in the [`docs/`](docs/README.md) directory:
- [Getting Started](docs/getting-started.md)
- [Agents](docs/concepts/agents.md) & [Tasks](docs/concepts/tasks.md)
- [Flows & Routing](docs/concepts/flows.md)
- [Tools & Approvals](docs/concepts/tools.md)
- [CLI Reference](docs/reference/cli.md)
- [Configuration](docs/reference/configuration.md)

*Note: The documentation is also embedded inside VAF — agents can access it via the `vaf_help` skill to help you draft new flows!*

---

## License

Copyright (C) 2026 Stefan Förster.

Distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**. See [`LICENSE.txt`](LICENSE.txt) for details.