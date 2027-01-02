# Visual Agent Forge

**Describe the work. Get a flow you can read, check and follow, running on your local models.** Visual Agent Forge (VAF) builds workflows from your description with a flow of its own, shows them as blocks, and runs them on [Ollama](https://ollama.com/) with agents, tools, scripts and your reviews, entirely on your own hardware.

[![tests](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/apfelmaennchen/VisualAgentForge/actions/workflows/tests.yml)
![Local first](https://img.shields.io/badge/runs%20on-Ollama-black)
![Platforms](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Files](https://img.shields.io/badge/config-Markdown%20%2B%20git-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-blue)

![Build a flow beside the block editor](docs/img/flow-builder.png)
*Describe the work, and a flow builds the flow: a real run of *Build a flow* with qwen3.8:27b for a morning inbox digest. `vaf_builder` (today `vaf_flow_writer`) drafted it with the project's own agents and tools in nine minutes, the flow check found no errors, a second model reviewed the design. The blocks show the result; nothing is saved until you take it over.*

> **Status: pre-release (0.x).** VAF is used daily by its author, but it has not yet been tried on
> many other computers. Expect rough edges; files and settings may still change between versions.
>
> - **Tested:** on Linux (Ryzen AI Max 385, 64 GB) with the [recommended models](docs/getting-started.md#choosing-models);
>   the automated tests run on Linux, macOS and Windows. [Which models we measured, and how](docs/reference/model_benchmarks.md).
> - **What a built flow needs from you:** the builder gets the mechanics right (steps, review, scripts);
>   the prompts of its agents you sharpen after the first run, with the run record and what you
>   corrected in the review ([how](docs/concepts/flows.md#build-a-flow)).
> - **One person per VAF:** the UI has no login and listens on this computer only. Several people on one
>   computer each run their own ([how](docs/getting-started.md#several-people-on-one-computer)).
>   Script steps in flows run with your rights, without a sandbox: run flows you understand.
> - **Problems and ideas:** [GitHub issues](https://github.com/apfelmaennchen/VisualAgentForge/issues);
>   security problems privately, see [SECURITY.md](SECURITY.md) (also what VAF does and does not protect).

---

## What is VAF?

A chat is good for a single question. Work you do every week (checking invoices, collecting sources, summarizing documents) wants a process you can rely on, not a chat.

Visual Agent Forge builds such processes with local models on [Ollama](https://ollama.com/), so your data stays on your computer. Describe what should happen, and a builder drafts the **flow**: a readable sequence of steps where models do what needs judgment, tools and scripts do the rest. VAF checks the draft and tries it on example data before it runs. Where it matters, you decide: nothing is sent, deleted or saved without your approval.

And every run can be followed: each step, each input, each model call. VAF is not a black box but a workshop where you see, and learn, how AI agents actually work.

- **Visual:** every flow is a column of blocks (*Ask an agent*, *Repeat with each*, *Ask a person*, *Run a script* …) with pills that show where each value comes from, or the same file as YAML. Both edit the same Markdown file.
- **Forge:** VAF builds flows with a flow of its own. *Build a flow* hands its writer `vaf_flow_writer` the project's agents, tasks and tools, checks the draft (YAML, names, tool arguments, the fields of tool data, a review before every step that sends or deletes) and lets the builder correct what the check finds. You see every round, a checklist for the design, and you decide.
- **Transparent:** a project is a folder (`agents/`, `tasks/`, `flows/`, `skills/`, `scripts/`, `knowledge/`), and agents, tasks, skills and flows in it are Markdown files with YAML frontmatter, ready for git; there are no hidden prompts. Every flow run leaves a run record: each step with what went in and came out, the agents' instructions, tool calls and approvals.

### Why flows, not one agent that does it all

An agent that decides every next step itself (a ReAct loop) is flexible:
that is what a chat with Trico is, and it is right for a question. For work
that should run the same way every time it fits less well: a local model
loses its way, calls a tool again and again or stops early, and afterwards
it is hard to tell why. A flow fixes the order of the steps; each agent gets
one small job inside it (rate this page, write this letter), scripts and
tools carry the data between the steps, and the check knows what each step
gives. The model's judgment goes where it is needed, not into the plumbing.

---

## ✨ Key features

- 🧩 **Flows that combine:** agent steps for judgment, tool steps that need no model (zero tokens), Python scripts for arithmetic and reshaping, System One decision steps with probabilities (`choice`, `yes_no`, `score`), loops, conditions and sub-flows.
- 🛠️ **A flow that builds flows:** describe a job (a few lines of example data help), and *Build a flow* drafts, checks and corrects it, writing a new task or a lean agent along when the project has none. Which local model builds flows well, we [measured](docs/reference/model_benchmarks.md#in-short-which-model-for-what): qwen3.8:27b builds most reliably (slowly), inkling-2-mini about twice as fast, qwen4 faster still and more often wrong; none gets every flow right, and smaller models' drafts pass the check and do not always do the job, so read a built flow before you trust it (a design checklist beside the result helps).
- 🛑 **Human in the loop:** review steps pause a flow for your decision; tools that send, delete or call outside services need your approval, and a flow that would run them unasked does not pass the check.
- 🧾 **Run records:** every run writes a Markdown record of what happened into its work folder: the audit trail of local AI.
- 🔄 **Triggers:** flows start on a schedule, for files dropped into a folder, for new mail (IMAP), from a webhook, or when the knowledge base is reindexed.
- 💬 **Trico** (*tri*, three, brought together: the model's judgment, the tools' work and your decision): a companion who remembers you, answers from your documents, starts your flows and points you to *Build a flow* when a job should become one.
- 📚 **Local knowledge base:** hybrid search over your documents (`sqlite-vec` embeddings plus BM25 full-text search, optionally reranked), for Trico and for flows.
- 🔒 **Local and private:** Ollama and your own file system; your data stays on your machine unless you allow a cloud model or a tool that goes online.
- 🚀 **Made for Ollama:** cache-friendly history, one context size for all agents (no reloads), and `vaf bench` to measure which model suits your hardware.
- 🔀 **Other servers through the VAF Router:** VAF is developed for Ollama, and the [router](docs/reference/router.md) puts Ollama's API in front of servers of the OpenAI API (llama-server, Gufo, FastFlowLM, vLLM, a cloud provider) and other Ollamas, also on other machines. An agent picks its server by its model name; tool calls stream as they do with Ollama. On a Ryzen AI Max, Qwen4 35B-A3B on Gufo behind it read a prompt about 2.8 times as fast as on Ollama, and the router starts a local Gufo (GPU) or FastFlowLM (NPU) itself when an agent needs it.

![An agent's turn with its approval and telemetry](docs/img/telemetry.png)
*Every agent turn shows what it did and what it cost: a fact stored only after approval (outside content was in the conversation), how full the context got, what the model got, and the time per phase. The agent's file is beside it, no hidden prompts.*

---

## 📄 An example: a dossier from your documents

"What do my sources say about X, and where do they disagree?", over a
folder of papers, locally. The example flow *Synthesize documents* reads
every document in full, part by part (no passage left to a search); one
agent writes the dossier from the summaries with the file name on every
statement, and a last step checks it by code: numbers that are in no
summary, sources it never cites. *Build a flow* drafted it from a request
of a few lines with qwen3.8:27b; four papers take under four minutes with
gemma4:26b. The run record shows each document's summary and what the
dossier agent got.

---

## 🚀 What it is good at

The jobs are ordinary on purpose: they have to run the same way every time.
What VAF adds is how: code does what code can, a model only what needs
judgment, and you decide where it matters.

- **Describe it, get a flow.** A few lines and some example data; *Build a
  flow* drafts the flow, checks it, tries it on your examples and fixes what
  fails, in about five minutes with a fast local model.
- **More text than a model can hold.** Every document of a folder read in
  full, part by part, and one dossier on your question with sources and
  contradictions; its numbers and citations checked by code, not by trust.
- **A list, one item at a time.** Overdue invoices from a CSV, mails in an
  inbox, sources from a web search: a script finds them, you check the list,
  an agent writes one reminder, summary or rating per item.
- **Runs without you, stops for you.** Every morning, for each file dropped
  into a folder, for a mail from a known sender (DKIM-checked), a webhook or
  a value that changed: the flow starts itself and waits at the review
  before anything is sent, moved or deleted.
- **A companion you can write to.** Trico in the browser or by mail: he
  remembers what you told him, answers from your documents, hands work to
  specialist agents and starts your flows.
- **Grows your knowledge base.** Search, read, rate and review sources, and
  the ones you keep become searchable for every agent.

These are examples, not the limit. The same blocks (agent, tool, script,
decision, loop, condition, review, sub-flow, trigger) combine into other
processes: a planner agent that splits a goal into tasks, other agents that
carry them out one by one, you checking the plan in between and a last
agent checking the result is a flow of these blocks, too. If you can
describe the steps, VAF can most likely run them.

![The dashboard with triggers, what waits for you, and every run](docs/img/dashboard.png)
*The dashboard: the switched-on triggers (a digest every morning, a mail chat that lets in only a DKIM-signed sender), what waits for your decision, every run and chat, and which agent used which model how much.*

---

## 🛠️ Install

You need:
- [Ollama](https://ollama.com/download) running on your machine (other servers can join through the [VAF Router](docs/reference/router.md))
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

To install exactly the pre-release `0.1.0rc1` instead of the newest state
of `main`, install it by its tag (one line; start VAF afterwards with
`visual-agent-forge` as above):

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git@0.1.0rc1
```

On first start, VAF checks Ollama, suggests the models (`gemma4:12b` for the agents, `qwen3-embedding:4b` for the knowledge base) and downloads what is missing. Then open **http://localhost:8000**.

Update any time with `uv tool upgrade visual-agent-forge` (an install by
tag stays on that tag: install again with a newer tag, or without one).

## 🧭 First steps

1. **Create a project:** click ➕ next to the project selector. VAF sets up a git repository with the core agents and the flow *Build a flow*; example packs (mail, invoices, references …) come on request.
2. **Meet Trico:** he opens first, remembers you, and answers from your documents.
3. **Build a flow:** *Flows* › *Edit* › ➕ a new flow; the builder opens beside it. Describe the job, press *Build*, watch the rounds, check the design, take it into the blocks and save.
4. **Run it:** *Run*, fill in the inputs, press ▶; review steps wait for you, the result and its run record follow.
5. **Add documents:** *Knowledge*, upload PDFs or web pages, then ask Trico about them or use them in a flow.
6. **Measure your models:** `vaf bench gemma4:12b gemma4:26b` compares speed and correct tool use on your hardware.

The [getting started guide](docs/getting-started.md) walks through all of it, including mail, triggers and your own agents.

## 📖 Documentation

The full guides are in [`docs/`](docs/README.md); Trico knows them too and answers questions about VAF.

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
