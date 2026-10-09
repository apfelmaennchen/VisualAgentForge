# Visual Agent Forge

**Put your Ollama models to work.** Turn local LLMs into reliable agents that read your mail, process spreadsheets, search documents, write invoices and letters, and draft replies, completely on your own machine.

Organize work into repeatable, traceable flows. **Nothing sensitive happens without your explicit OK.**

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

You've pulled great local models. Chatting in Open WebUI is nice, but repetitive work stays the same: client reports, tender proposals, invoices, or sifting through a busy inbox.

**Visual Agent Forge (VAF)** upgrades your local setup from simple chats to **agents, tasks and structured flows** running on [Ollama](https://ollama.com/). It comes with 44 built-in tools, a local knowledge base with a measurable hybrid search, PDF document generation from templates (invoices, letters, CVs, charts), and a UI to build, run and supervise your agents. Flows **start themselves** (on a schedule, for new files or mails, from a webhook) and can **decide with probabilities** instead of generated text. VAF doesn't replace your chat UI: Open WebUI is fantastic for **chatting** with your models; VAF adds what comes next, **putting them to work**.

![An agent waits for approval before it sends an email](docs/img/chat-approval.png)
*Human in the loop: an agent drafts an email and waits for your approval. You see recipient, subject, attachments and text before deciding.*

### Why VAF

- **A workbench, not a framework.** Agent frameworks are libraries for developers who write code. VAF is for people who want real work done by their local models: build agents and flows in a UI, run them, check them, and never need to program (but read and diff everything if you like).
- **Nothing hidden.** What an agent runs with stands in its file: its model, its options, its tools and skills; VAF adds no options of its own. Every answer names its model and options, the inspector shows what an agent fills before your first word, and every tool call, sub-agents' included, stays open to check.
- **Made for Ollama, not just compatible with it.** One context size for all agents, so handing work between them does not reload the model; a history built as the model saw it, so Ollama can reuse its cache; multi-token-prediction models; and `vaf bench` to find the best setup on your hardware.
- **Measured, not guessed.** The knowledge search and the model choice come with tools to measure them on your own documents and your own machine (`vaf knowledge eval`, `vaf bench`).
- **Plain files and git.** Agents, tasks, skills and flows are Markdown in your project folder: versioned, diffable, yours.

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

**4. Ask your documents.** Open **Knowledge**, upload a PDF or Word file and update the index (🔍), or add a web page with the globe icon (a Wikipedia article comes with its headings, tables and infobox). Then ask Rufus about it, or run the flow **Summarize a document**: it reads the file part by part and writes a summary of each part plus an overview.

**5. Plan a weekend.** Run **Weekend trip planner** with two or three places near you: an agent checks route and weather for each (OpenStreetMap, Open-Meteo, no API keys), a script ranks them, you pick one, and the weather decides whether the day plan is for indoors or outdoors. Open the steps to see how loops, a script, a review and a condition work together.

**6. Let a flow decide** (optional, experimental). With Ollama v0.35 or later and a System One model (`ollama pull nimble`, or `vaf setup --with-decisions`), run **Triage a message**: a decision step answers three questions about a customer message at once (which team, urgent or not, how upset) with the model's probabilities, no text generated. Sure answers are routed on their own, unsure ones come to you with the model's guess pre-selected. **Compare decision and agent** puts the same questions to a chat agent next to it.

**7. Let it run on its own.** Open a flow in *Edit* mode and add a trigger: a schedule (e.g. Mondays at 7:00), an interval, a folder (a run for every new file), a mailbox (a run for every new mail), a webhook URL, or the end of another flow. Switch it on in the Flows view; the dashboard shows what is scheduled and what ran.

**8. Build your own agent.** Open **Agents**, switch to *Edit* and describe what you need ("an agent that reads a CSV of orders and answers questions about them"). The built-in assistant writes the agent file; **→ Agent inspector** takes it over, **Save** creates it. Tasks and skills work the same way.

**9. Connect your mail** (optional). Put your IMAP and SMTP settings into the project's `.env` (see below). Then try **Sort the inbox** and **Answer an email**: suggestions come as a table, every mail that would be sent waits for your approval. A mail trigger runs a flow for every new mail in a folder.

Everything you created is a Markdown file in the project folder: read it, diff it, roll it back with git.

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A flow run: an agent does research, a review step waits for your decision, a condition picks the next step.*

---

## What you get

- **Your models, your rules.** Pick the model per agent: a small, fast one for triage, a larger one for writing, a vision model for scans. One context size for all agents (`VAF_DEFAULT_CONTEXT`), any Ollama option per agent, and Ollama on another machine via `OLLAMA_HOST`.
- **44 tools.** Mail (IMAP/SMTP), CSV/Excel spreadsheets, PDFs, OCR, documents as PDF with Typst (invoices, CVs, letters, charts), web search and scraping, REST APIs, OpenStreetMap, local knowledge search, sub-agents, starting flows from the chat. You choose which tools each agent gets.
- **Human-in-the-loop safety.** Sending or deleting mail and API calls that change something (anything but GET) wait for your approval, showing the exact arguments. Add any other tool per agent.
- **Flows without code.** Combine agents with tool steps, loops, conditions, sub-flows and review steps in a visual editor. Tools hand flows their results as data, and review steps show them as tables. Pause, step through, or restart a run at any step.
- **Flows that start themselves.** Triggers run a flow on a schedule or interval, for every new file in a folder, for every new mail, when a watched tool finds something (stock below 10), when its secret webhook URL is called, after another flow (or when it failed), or when a document was indexed. Missed runs are caught up after a restart, every run lands in the history, and `vaf flow run` works from cron too.
- **Decisions with probabilities** (experimental). A decision step asks a System One model (Ollama v0.35+, e.g. `nimble`) one or more questions about a message or a result: pick one of several options, yes or no, or a score on a scale. The answer comes with its probability and a confidence, so a flow can act alone when the model is sure and ask you when it is not.
- **Slim agents, skills on demand.** An agent loads the instructions it needs (a skill) when a job calls for it, which keeps small models focused. Delegation to other agents goes through skills too.
- **Git-friendly plain text.** Agents, tasks, skills and flows are Markdown files with YAML frontmatter in a per-project git repository.
- **Offline knowledge base.** PDFs (with local OCR), texts, presentations and spreadsheets (Microsoft Office and OpenDocument), web pages, e-books and Markdown in `knowledge/`, hybrid search (vectors + full text), optional reranking, all local; see [how good the search is](#knowledge-search-measured).
- **Complete audit trail.** Every run records prompts, thinking, tool calls, models with their options, tokens and timing; sub-agents' sessions are listed under the session that called them; `vaf tool-calls` lists every tool call.
- **See the cost of an agent.** The inspector shows what an agent's prompt, skills and tools fill before your first word, estimated while you edit and counted by its model on request; `vaf bench` compares models and agents as they run on your computer.

---

## Knowledge search, measured

Agents find your documents with a **hybrid search**: the meaning of the question (vectors from `qwen3-embedding`, the question embedded with an instruction) and its words (a full-text index on word parts, so *Proben* also finds *Bodenproben*), fused by rank. Documents are cleaned before indexing: link URLs, footnote marks, running headers and footers of PDFs go, headings stay, so every chunk knows its section. A model can rerank the best candidates on request.

How well it works is not a promise but a number: `vaf knowledge eval` asks questions with known answers and reports, per question, where the right passage lands, on each side of the search and after reranking, compared with the previous run. Two test sets come with the source (`tests/data/`):

| Test set | Hybrid search, top 5 | Top 1 | Meaning side alone, top 1 | With reranking, top 1 |
|---|---|---|---|---|
| *Hybride Suche*: 4 short German documents, 8 questions, half made for the keyword side (codes, passwords) | 8 / 8 | 6 / 8 | 7 / 8 | 8 / 8 |
| *Raumfahrt*: 7 Wikipedia articles (German, English) loaded with their headings, 68 questions, many in other words or the other language | 58 / 68 | 36 / 68 | 38 / 68 | 53 / 68, 66 in the top 5 |

Measured with `qwen3-embedding:4b`, chunks of about 260 tokens and `gemma4:26b` for reranking. What we learned on the way, and kept: smaller chunks (one topic per vector) and indexes without URLs helped; overlapping chunks made it worse and are off. Headings help the meaning side and the reranking most. The fusion counts a side's first place much more than a chunk both sides find lower down (k 5, keywords at half weight): with the textbook setting (k 60, even) it had 33/68 on place 1, now 36/68. The meaning side alone still has a little more on this set (38/68), but it misses the codes and numbers the keyword side finds (the Hybride Suche set). Reranking reads the passages and puts the most answers first (53/68, MRR 0.87); `VAF_KNOWLEDGE_RERANK=model` lets the agents' search use it too, at a few seconds per search. Measure your own documents with your own questions; the [knowledge guide](docs/concepts/knowledge.md#measuring-the-search) shows how.

---

## Configuration

**Models.** The defaults work on a single local GPU. What works well:

- `gemma4:12b` (default): a good all-rounder for agents with tools and for images; with a slim agent (one or two tools, or one skill) and a smaller context (`VAF_DEFAULT_CONTEXT=16384`) the first choice for small GPUs.
- `gemma4:26b`: noticeably better writing and summaries; worth it for Rufus and for letters if your GPU has room.
- The MTP variants (multi-token prediction, same answers): `bvassie/gemma4:12b-it-qat-mtp` and `bvassie/gemma4:26b-a4b-it-qat-mtp`. They write 1.5–3× faster for about 2 GB more memory. Measured on a Ryzen AI Max 385 (64 GB shared, Vulkan), an agent with all tools, a follow-up question with two weather lookups: 12b 36 s → 12 s with MTP, 26b 18 s → 14 s; a 31b took 47–79 s.
- Small models do best with slim agents and one skill at a time; let flows do the exact parts with tool steps. New projects bring three general agents: `default_slim` (8 tools, for 8–16 GB), `default_agent` (28 tools) and `default_max` (all tools); all with one context size, `VAF_DEFAULT_CONTEXT` (32k), since Ollama reloads a model whose context size changes.
- `nimble` for decision steps (optional, Ollama v0.35+; `VAF_DECISION_MODEL`, `vaf setup --with-decisions` pulls it).
- No GPU? Ollama cloud models (names ending in `-cloud`, after `ollama signin`) work too; a project allows them with `ALLOW_CLOUD_MODELS=true` in its `.env`, because prompts then leave your machine.

Which model is fastest on your computer, and still calls its tools right? `vaf bench gemma4:12b bvassie/gemma4:12b-it-qat-mtp` measures them with the same two chat prompts and prints a table like the one above ([measuring models](docs/reference/cli.md#measuring-models)).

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
- [Flows](docs/concepts/flows.md): steps, review, [decisions](docs/concepts/flows.md#decisions-decision), [triggers](docs/concepts/flows.md#triggers-flows-that-start-themselves), templates, running from cron
- [Tools and approvals](docs/concepts/tools.md), [tool reference](docs/reference/tools.md)
- [Knowledge base](docs/concepts/knowledge.md): indexing, web pages, the hybrid search and [measuring it](docs/concepts/knowledge.md#measuring-the-search)
- [CLI](docs/reference/cli.md) (`vaf flow run`, scheduled runs) and [configuration](docs/reference/configuration.md)

---

## License

Copyright (C) 2026 Stefan Förster.

Distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**. See [`LICENSE.txt`](LICENSE.txt) for details.
