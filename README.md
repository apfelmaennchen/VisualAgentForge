# Visual Agent Forge

**Describe the work. Get a flow you can read, check and trust, running on your local models.** Visual Agent Forge (VAF) builds workflows from your description with a flow of its own, shows them as blocks, and runs them on [Ollama](https://ollama.com/) with agents, tools, scripts and your reviews, entirely on your own hardware.

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

![Build a flow beside the block editor](docs/img/flow-builder.png)
*Describe the work, and a flow builds the flow (an example run, the builder's answers scripted for the picture): `vaf_builder` drafts with the project's own agents and tools, the flow check found two errors, one correction fixed them. The blocks show the result, the design checklist sits beside it, and nothing is saved until you click Save.*

---

## What is VAF?

VAF turns a description of your work into a **flow**: a readable sequence of steps where local models do what needs judgment, tools and scripts do the rest, and you review where it matters. It runs on [Ollama](https://ollama.com/), on your own hardware.

- **Visual:** every flow is a column of blocks (*Ask an agent*, *Repeat with each*, *Ask a person*, *Run a script* …) with pills that show where each value comes from, or the same file as YAML. Both edit the same Markdown file.
- **Forge:** VAF builds flows with a flow of its own. *Build a flow* hands `vaf_builder` the project's agents, tasks and tools, checks the draft (YAML, names, tool arguments, the fields of tool data, a review before every step that sends or deletes) and lets the builder correct what the check finds. You see every round, a checklist for the design, and you decide.
- **Transparent:** agents, tasks, skills and flows are Markdown and YAML files in git; there are no hidden prompts. Every flow run leaves a run record: each step with what went in and came out, the agents' instructions, tool calls and approvals.

---

## ✨ Key features

- 🧩 **Flows that combine:** agent steps for judgment, tool steps that need no model (zero tokens), Python scripts for arithmetic and reshaping, System One decision steps with probabilities (`choice`, `yes_no`, `score`), loops, conditions and sub-flows.
- 🛠️ **A flow that builds flows:** describe a job (a few lines of example data help), and *Build a flow* drafts, checks and corrects it, writing a new task or a lean agent along when the project has none. In our tests with gemma4:12b, gemma4:26b, gemma4:31b and qwen3.8:27b the drafts passed the check after at most one correction; the check does not judge the design, so a checklist beside the result helps you do that.
- 🛑 **Human in the loop:** review steps pause a flow for your decision; tools that send, delete or call outside services need your approval, and a flow that would run them unasked does not pass the check.
- 🧾 **Run records:** every run writes a Markdown record of what happened into its work folder: the audit trail of local AI.
- 🔄 **Triggers:** flows start on a schedule, for files dropped into a folder, for new mail (IMAP), from a webhook, or when the knowledge base is reindexed.
- 💬 **Rufus:** a companion who remembers you, answers from your documents, starts your flows and points you to *Build a flow* when a job should become one.
- 📚 **Local knowledge base:** hybrid search over your documents (`sqlite-vec` embeddings plus BM25 full-text search, optionally reranked), for Rufus and for flows.
- 🔒 **Local and private:** Ollama and your own file system; your data stays on your machine unless you allow a cloud model or a tool that goes online.
- 🚀 **Made for Ollama:** cache-friendly history, one context size for all agents (no reloads), and `vaf bench` to measure which model suits your hardware.

---

## 💡 How VAF compares

| | **Open WebUI / chat apps** | **Flowise / Langflow / n8n / Dify** | **CrewAI / LangGraph** | **Visual Agent Forge** |
| :--- | :--- | :--- | :--- | :--- |
| **Made for** | Interactive chat | Visual graph automation | Writing agents in Python | **Workflows of local agents, tools and people** |
| **Building a workflow** | – | Drag nodes, wire them (n8n Cloud: an AI builder) | Write code | **Describe it: a flow drafts, checks and corrects it, with a local model; blocks to adjust** |
| **Your setup lives in** | The app's database | Graph JSON in the app | Python code | **Markdown and YAML in git** |
| **What happened** | The chat | Execution logs | Your own logging | **A run record per run, every step open** |
| **Human in the loop** | You read each answer | Limited | Interrupts in code | **Review steps and approval cards in the UI** |

**An example: a dossier from your documents.** Ask "what do my sources say
about X, and where do they disagree?" over a folder of papers, locally:

- **Chat with documents** (Open WebUI, AnythingLLM, LM Studio, GPT4All):
  the model sees the 5 to 20 passages most similar to the question
  (retrieval, RAG). Fine for a fact; a synthesis misses whatever does not
  sound like the question.
- **NotebookLM-style apps** (Open Notebook): sources, notes and summaries
  per source, then a chat over them.
- **Research tools:** [PaperQA2](https://github.com/Future-House/paper-qa)
  answers from scientific papers with citations (local models through
  LiteLLM, with some setup); [GraphRAG](https://github.com/microsoft/graphrag)
  answers questions about a whole collection, after the model has read every
  passage to build its graph.
- **Build the pipeline yourself:** n8n or Dify with an Ollama node and a
  loop, or a Python script with LlamaIndex or LangChain (map-reduce
  summaries).

VAF ships that pipeline as the example flow *Synthesize documents*: every
document is read in full, part by part (no passage left to a search), one
agent writes the dossier from the summaries with the file name on every
statement, and a last step checks it by code: numbers that are in no
summary, sources it never cites. *Build a flow* drafted it from a request
of a few lines with qwen3.8:27b; four papers take under four minutes with
gemma4:26b. The run record shows each document's summary and what the
dossier agent got.

---

## 🚀 What you can do with it

- **Inbox triage:** an agent reads new mail and suggests where it goes as a table; you review, and the moves run after your OK.
- **Payment reminders** (the flow in the picture above, built with *Build a flow*): a script finds what is overdue in a CSV, you check the list, an agent drafts one friendly reminder per customer.
- **From notes to invoice:** type the items as you would say them, check the table, get a PDF rendered with Typst and a drafted email.
- **A dossier from your documents:** every paper in a folder read in full, one dossier on your question with sources, contradictions and open questions, its numbers and citations checked by code.
- **Reviewing documents:** an employment reference graded sentence by sentence, with a decision model sorting first and an agent only for the unsure ones.

![Rufus beside his welcome panel](docs/img/rufus.png)
*Rufus opens first: what he can do, where the project stands, and a click puts a question into the message field.*

![A flow waits for a person to review the research](docs/img/flow-review.png)
*A running flow: an agent drafted the research, a person reviews and decides, the flow carries on.*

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

1. **Create a project:** click ➕ next to the project selector. VAF sets up a git repository with the core agents and the flow *Build a flow*; example packs (mail, invoices, references …) come on request.
2. **Meet Rufus:** he opens first, remembers you, and answers from your documents.
3. **Build a flow:** *Flows* › *Edit* › ➕ a new flow; the builder opens beside it. Describe the job, press *Build*, watch the rounds, check the design, take it into the blocks and save.
4. **Run it:** *Run*, fill in the inputs, press ▶; review steps wait for you, the result and its run record follow.
5. **Add documents:** *Knowledge*, upload PDFs or web pages, then ask Rufus about them or use them in a flow.
6. **Measure your models:** `vaf bench gemma4:12b gemma4:26b` compares speed and correct tool use on your hardware.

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
