# Getting started

**From nothing to a first chat and a first flow run in about ten minutes
(plus the model download).**

## What you need

- [uv](https://docs.astral.sh/uv/) (installs VAF and its Python). Not there yet?
  `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS, Linux) or
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
  (Windows), then open a new terminal
- [Ollama](https://ollama.com/), running (`ollama serve` or the Ollama app)
- Enough RAM or VRAM for the model you choose: the default `gemma4:12b`
  (a 12B model, several GB) does chat, tool calls and images; cloud models
  work too, see *Choosing models*

## Install and start

```bash
uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
visual-agent-forge
```

The first start in a terminal asks which models to use, by the size of
your GPU's memory (a graphics card's own, or the share of shared memory
the GPU may use, e.g. on an AMD Ryzen AI or Apple Silicon); VAF does not
guess it:

| Choice | GPU memory | Agents and chat | Builder (`vaf_builder`, `vaf_flow_writer`) |
|---|---|---|---|
| 1 Small | up to 12 GB | `gemma4:e4b` | `gemma4:e4b`: build flows on a bigger computer or with a cloud model, run them here |
| 2 Standard (Enter) | 12 to 24 GB | `gemma4:12b` | `gemma4:12b`: read the flows it writes before you trust them |
| 3 Large | 32 GB or more | `gemma4:26b` | `qwen3.8:27b` (about 40 GB to download for both) |
| 4 Custom | | each model yourself | |

The sizes come from [our measurements](reference/model_benchmarks.md#in-short-which-model-for-what):
writing flows asks more of a model than running them. A size only fills
in the settings (`VAF_DEFAULT_MODEL`, `VAF_BUILDER_MODEL`, the embeddings
model); change any of them later. *Custom* asks for the chat, builder,
vision and embeddings model, lists the models already in Ollama with
what they can do (chat, tools, vision, embeddings; pick one by number),
suggests VAF's defaults (Enter takes them) and takes any name, also a
cloud model like `gemma4:31b-cloud` (it then asks whether cloud models may
be used). A model that cannot do the job, e.g. an embeddings model as chat
model, is questioned before it is saved. The choice is saved in
`~/VisualAgentForge/.env`; `vaf setup --models` asks again. A chat model
other than gemma4 gets a line after the choice: for qwen4 that the agents
of a new project carry its measured options as comments (thinking level,
draft, sampling) to uncomment; for a model nobody measured yet that its
agents run with the values of its model file
([agents](concepts/agents.md)).

On every start VAF checks Ollama and these models. In a terminal it offers
to pull missing ones (`Pull gemma4:12b now? [Y/n]`); the UI shows the same
as a banner with *Pull* buttons. From the terminal at any time: `vaf setup`.

Open **http://localhost:8000**. It starts on the *Dashboard* (see below).

Update later with `uv tool upgrade visual-agent-forge`. To work on VAF
itself: `git clone …`, `uv sync`, `uv run visual-agent-forge`.

## First project

Click ➕ next to *Project* in the sidebar, enter a name, tick the
example packs you want, *OK*. The project is a folder in
`~/VisualAgentForge/projects/<name>/` and a git repository, with the agents
for chat and Trico and the packs you ticked:

```text
<project>/
├── agents/  tasks/  skills/  flows/   # definitions (Markdown + YAML header)
├── knowledge/                         # your files for the knowledge base
├── .env                               # secrets (mail, API keys), not in git
├── .env.example                       # every setting, with examples
└── .forge/                            # sessions, runs, index, work files
```

Every project has the flow *Build a flow*, built into VAF: describe a
flow, `vaf_flow_writer` writes it, the flow check checks it and the builder
corrects what it finds (see [Flows](concepts/flows.md)).

**Example packs** bring agents, tasks, skills and flows for one subject;
add them when you need them, also later:

| Pack | What it brings |
|---|---|
| `mail` | `email_manager` and its skills: find, sort and answer mail (Trico hands mail work to it); *Answer an email*, *Sort inbox* |
| `documents` | `document_designer` (Typst PDFs), *Write an invoice*, *Serial letters* |
| `tables` | `tabular_file_agent`: read, compare and change CSV and Excel files |
| `text` | *Proofread a text* (agent `proofreader`), *Summarize a document*, *Synthesize documents*, *Collect sources*, *Bibliography* |
| `decisions` | *Triage a message*, *Compare decision and agent* (decision model) |
| `weekend_trip` | `trip_planner`, *Weekend trip* (weather, travel time) |
| `code_review` | `code_review_agent`, and *Research with review*, an example of a review step and a condition (a research draft you approve or send back; not a code review) |

`vaf examples list` shows them (`*` = in the project), `vaf examples add
mail` adds one, `vaf examples update` brings the core and your packs up to
date when VAF brings newer versions: a file you did not change is replaced,
one you changed is kept and listed (`--force` replaces it too). What a pack
needs (the agents of its flows, their skills, sub-flows, scripts) is found
from the files themselves, so a pack is always complete; a project created
before packs existed has everything already, and `vaf examples update
<pack>` lists its files that differ from the template. A German pack for
employment references is not listed (it is not part of the release); it is
added by name: `vaf examples add arbeitszeugnis` ([example](examples/arbeitszeugnis.md)).

## The sidebar: what you work with, and the forge

The sidebar is the way into VAF. The **Dashboard** on top shows what runs
and what waits for you; below it:

| Part | Views | What you do |
|---|---|---|
| What you work with | Trico, [Knowledge](concepts/knowledge.md), [Flows](concepts/flows.md) | Talk with Trico, ask your documents, let flows do the work (and build new ones with the flow *Build a flow*) |
| **The Forge** | Workbench, [Agents](concepts/agents.md), [Tasks](concepts/tasks.md), [Skills](concepts/skills.md) | The workshop: try any agent, shape your own, turn a recurring request into a task, give agents procedures |

Trico opens when you start VAF the first time (the Workbench in a project
without him), later the view you used last (except the dashboard). Agents, Tasks and Skills work alike:
**Run** uses the thing (try an agent, run a task), **Edit** lets the
builder agent `vaf_builder` write it with you; **→ … inspector** takes its
answer into the inspector, where you save it.

## First chat

**Trico**, at the top of the sidebar, is the easiest start: a chat of its
own with the agent `trico`, one ongoing conversation (he looks up earlier
turns and remembers what matters), no selectors to get wrong. Beside him
the panel says what he can do (a click puts a question into the message
field) and where the project stands (documents, flows, what waits for
you). A document he makes or the knowledge file he answers from then
shows there by itself; his file is behind the 📄 icon.

*Workbench* is the chat with any agent and any session. Pick an agent and
ask, e.g. `vaf_default` for work with all tools. Picking Trico there opens
his own session `trico` too; any session can be opened, or started, by typing its name
into *Session Context* (➕ starts one with a generated name). The chat
opens the session and agent you had open last (per project and browser),
unless you come from the dashboard or a flow result, which open their session. You
see its thinking and tool calls live; attach files with the 📎 button, they
land in the session's work folder where the agent can read them. The book
icon on an attached file also puts it into the knowledge base: this chat
reads the file directly, later chats and flows find it by search once it
is indexed (in the background). A PDF, an image (PNG, JPG, SVG) or a
Markdown or text file shows in the inspector as soon as it is attached
(not over a file you opened there yourself), and again on a click on
its chip. A 👁 next
to the agent opens its file in the inspector on the right: model, tools,
skills, system prompt. 🗑 in *Session Context* deletes the session: its
history, its sub-sessions and its work folder (facts in the project memory
stay). A file open in another program cannot be deleted on Windows: the
rest goes, VAF names the file, and it stays in `.forge/workbench/`.

The input field takes several lines: Enter sends, Shift+Enter (or Alt+Enter)
starts a new line. 📋 loads a **task as prompt**: choose a task from `tasks/`, fill in
its inputs, and its prompt lands in the input field — the same prompt a
flow step would send, plus a line asking for the task's answer format
(JSON with its schema, CSV …; unlike in a flow it is asked for, not
enforced). Read or extend it, then send it to the agent you chose.

After reloading the page (or a restart), VAF opens the view you used last
in the project.

Ask about VAF itself too — agents with the `vaf_help` skill answer from
this documentation.

## First flow

*Flows › Run*, choose *Weekend trip planner*, keep the defaults (or enter
your own starting point and places), ▶. An agent checks route and weekend
weather of every place, a script ranks them, and the run stops at the
review step with a table: ☀️ or 🌧️, travel time, score. Pick a place, add
wishes if you like, *Submit*: rain or not decides whether the day plan is
for indoors or outdoors. No API keys needed (OpenStreetMap, Open-Meteo,
DuckDuckGo).

Switch to *Edit* to see how the flow is built (cards and the file side by
side), or open `flows/weekend_trip.md` in any editor: it uses an inline
Python function, a loop, an agent with its own tools and a skill, a script
from `scripts/`, a review step and a condition. *Research with review*
(`flows/example_review.md`) is the short one: draft, review, route.
*Summarize a document* (`flows/summarize_document.md`) reads an indexed
knowledge file part by part with tool steps (no model deciding what to
read), summarizes each part and writes an overview; *Synthesize
documents* runs it for every document of a folder and writes a dossier
on one question from the overviews; *Collect sources* finds web pages on
a topic, rates them and adds the ones you keep to the knowledge base;
*Bibliography* lists the documents of a folder with authors, year, title
and the URL each was taken from. From a
terminal: `vaf flow run weekend_trip -i home=Hamburg -i destinations="Lübeck, Bremen"`.

## Files in the browser

Agents and flows save their files in the project's work folder, one folder
per session. The folder icon in the chat's top bar (**Files of this
session**) and *Files of this run* in a flow's result open them in the
inspector: walk through the folders (the breadcrumb leads back up), click a
file to see it (PDF pages and images, Markdown, text and CSV as a table),
download, upload, create folders, delete, and add a work file to the
knowledge base (a copy, indexed in the background). The toggle switches to the
knowledge folder. Handy when VAF runs on another machine and you only have
the browser (e.g. through an SSH tunnel).

## Keeping track: the dashboard

The *Dashboard* icon left of the project selector (its badge counts what
waits for you) shows the project at a glance. **Activity | Sessions | Log**
on the left of its top bar switches between the overview, the session
manager and the log.

**Activity:**

- **Waiting for you:** review steps of flow runs and tool calls waiting for
  approval (e.g. an email to send). *Open* leads to the run or the chat
  where you decide. The badge on the dashboard icon counts them on every page.
- **Triggers:** the switched-on triggers of all flows, the next to fire
  first: what each watches (a schedule, a mail folder and its search, a
  folder), its next time or what it did last, files or mails waiting, a
  problem in red. The header counts those off. A click opens the flow
  with its *Triggers* panel, to switch it off or fire it. A fire shows at
  once.
- **Runs and chats** of the last 24 hours, 7 or 30 days, newest first, also
  those started by `vaf` from a terminal or cron: status, progress, how long
  they took, the error of failed ones. The selectors on top filter by
  status, by flows/chats and by period; a click opens the run in *Flows* or
  the session in the *Workbench*; ↻ on a failed flow run continues it at
  the failed step.
- **Queued:** when more agent turns want to run than
  `VAF_MAX_PARALLEL_JOBS` allows (4), the next ones wait in order; the
  *running* tile adds "· N queued", the chat says *Waiting for a free
  place*. See [configuration](reference/configuration.md#app-settings).
- **Clean up** (🧹 in the top bar) removes finished flow runs and chat jobs
  from the list, by age, and on request also runs waiting for a review
  (their review can then no longer be answered). Running work is never
  touched; chat histories, work files and the model usage stay.
- On the right, instead of the inspector, **system and statistics**:
  - model usage per agent and model: turns, prompt and output tokens,
    average and total time;
  - the project: folder, agents, tasks, flows and skills, the knowledge
    folder and its search index (files, chunks), sessions, database and
    work file sizes;
  - Ollama and the configured models (installed, missing, optional) and
    the VAF version.

It refreshes every few seconds (Ollama every 30 seconds).

**Sessions:** every session of the project, most recently used first: its
turns (sub-agents' and loop iterations' counted in), the files in its work
folder, when it was last used and what it started with; an icon tells
chats, flow runs and test sessions (of the Agents, Tasks and Skills views)
apart. *Search* (name or first message), *Kind* and *Last use* ("unused for
30 days") filter the list; a click opens the session in the *Workbench*.

- **Download** (⬇) saves it as JSON: every turn with its tool calls,
  results and telemetry, its sub-sessions (a flow run's loop iterations
  and sub-agents) under `sub_sessions`; the format is the API's
  `GET /api/v1/sessions/{session_id}/history` with `max_turns=0` (all
  turns; a number gives the last ones, the default is 10). To read a
  conversation outside VAF, to get back what a turn wrote, or before you
  archive or delete it.
- **Archive** keeps a session whole (history, files, the agents' history
  search) but takes it out of the session selectors of the Workbench and
  the flow view; the 🗃 switch shows archived ones, *Restore* brings one
  back.
- **Delete** removes its history and work folder, after asking (facts in
  the project memory stay). A session a job runs in is skipped.
- Tick several (or all shown) for *Archive*, *Restore* or *Delete* at once,
  e.g. every test session unused for 30 days.

**Log:** the newest entries of VAF's log file `~/VisualAgentForge/log/vaf.log`
(all projects; rotated at 10 MB, 5 old files kept): time, level, message
(with tracebacks) and source file. *Level* hides less important entries,
*Filter* searches messages and file names, *Follow* reloads every few
seconds and keeps the newest in view. Useful when a job fails or a model
does not answer — and to attach to a bug report.

At level *Info* the log shows what VAF does, one line each:

- jobs starting and ending (agent, session, duration, number of tool
  calls), every tool call (tool, ok or the error, duration), tool
  approvals waiting and decided;
- flow runs: start, end, a review step waiting and answered (yes/no fields
  only), pause, resume, restart, cancel, deleting a run;
- agents, tasks, flows and skills created, saved or deleted (which file,
  not what changed: git shows that), knowledge files and folders uploaded,
  created or deleted, indexing runs (start, each file, a summary, the
  model's real tokens per chunk), sessions deleted, new projects;
- Ollama becoming reachable or not (once per change), model pulls.

*Warning* also shows accesses the safety rules refused: a tool asking for
a path outside its session, a private host, a secret for the wrong host.
Content (prompts, answers, tool arguments and results, review texts)
stays out of the log, it is in the project's database; `vaf tool-calls`
shows the tool calls. Requests to the API with a wrong or missing API key
are always logged as warnings (method, path, client address; never the
key). The server logs no line per HTTP request (the dashboard asks every
few seconds while it is open); `VAF_ACCESS_LOG=true` switches that on, e.g. to follow another
app using the API.

## Choosing models

**The models we recommend.** We measured many local and cloud models in
the roles VAF needs (agents, building flows, decisions, the knowledge
search); the [model benchmarks](reference/model_benchmarks.md) have the
runs and the numbers. What came out of them:

| Role | Model | Setting |
|---|---|---|
| Agents, chat, flows | `gemma4:12b` (the default); `gemma4:26b` with 32 GB or more | `VAF_DEFAULT_MODEL` |
| Small computers (up to 12 GB) | `gemma4:e4b` (the size *Small*); `gemma4:e2b` only with 8 GB, it is noticeably more limited | `VAF_DEFAULT_MODEL` |
| Building flows (`vaf_flow_writer`, `vaf_builder`) | `qwen3.8:27b` | `VAF_BUILDER_MODEL` |
| Decision steps | `nimble` | `VAF_DECISION_MODEL` |
| The knowledge search | `qwen3-embedding:4b` | `VAF_DEFAULT_EMBEDDINGS_MODEL` |

Optional: `gemma4:31b` (the same answers as `gemma4:26b`, three times as
slow), `gpt-oss:20b` (fast and right as an agent with 13 GB, not yet
tried in flows). Reranking the knowledge search needs no further model:
`gemma4:e2b` as `VAF_RERANKER_MODEL`, or `nimble` with
`VAF_KNOWLEDGE_RERANK=decision` ([knowledge](concepts/knowledge.md)).

Agent files say `model: default` (or `default-vision`) or name a model.
The defaults are set in `~/VisualAgentForge/.env`:

```bash
VAF_DEFAULT_MODEL=gemma4:12b          # agents with model: default
VAF_DEFAULT_VISION_MODEL=gemma4:12b   # the image analyzer (same model: one download)
```

`gemma4:12b` is the default because it calls tools consistently and also
reads images, so one download serves all example agents. With about
19 GB to spare, `gemma4:26b` writes better and is even faster (a mixture
of experts: only 4B of its parameters work per token; on a Ryzen AI Max
385 the bench took about 31 s against 50 s for `gemma4:12b`): pull it and set
`VAF_DEFAULT_MODEL` to it (and `VAF_DEFAULT_VISION_MODEL` if it should
analyze images too). Ollama's `gemma4:12b` comes with multi-token
prediction (a draft head that writes about twice as fast; the answers stay
the same): pull it again after an Ollama update to get it. Not
`gemma4:12b-it-qat`: without the draft head it writes half as fast.
Community uploads can disappear; copy one you depend on with `ollama cp`
under a name of your own. Which one
suits your computer: `vaf bench gemma4:12b gemma4:26b` measures both as
agents, with tool calls ([measuring models](reference/cli.md#measuring-models)).

Agents need a model with **tool calling**. Tool results (a spreadsheet, a
PDF) fill the context quickly: raise `num_ctx` in the agent's `options` if
answers get cut off; the telemetry under each answer shows how full it was.
Without suitable hardware, a project can allow Ollama cloud models
(`ALLOW_CLOUD_MODELS=true` in its `.env`, after `ollama signin`); answers
from the cloud are marked ☁.

## Mail, APIs and other settings

Copy what you need from the project's `.env.example` into its `.env`, e.g.
`IMAP_SERVER`, `IMAP_USER`, `IMAP_PASSWORD` for the mail tools. Sending
mail, deleting mail and writing to APIs wait for your approval by default.
Details: [configuration](reference/configuration.md), [tools](concepts/tools.md).

## Several people on one computer

**One VAF per person.** Within one VAF, projects are kept apart against
mistakes, not against intent: the UI has no login and its project
selector shows every project, a flow's script steps run Python or any
program with VAF's rights (no sandbox), and the log is shared. The
operating system separates people reliably: each runs their own VAF under
their own account. Ollama stays one server for all.

1. **Install once for everyone** (Linux; as administrator):
   ```bash
   sudo UV_TOOL_DIR=/opt/vaf/tools UV_TOOL_BIN_DIR=/usr/local/bin \
     uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git
   ```
   Updates the same way with `uv tool upgrade visual-agent-forge`.
2. **Each person's data stays in their home:** `~/VisualAgentForge`
   (`VAF_DIR`) with their projects, settings, log and databases. Run
   `visual-agent-forge` once in a terminal as that person to choose the
   models.
3. **A port each**, in that person's `~/VisualAgentForge/.env`:
   ```bash
   VAF_API_URL=http://localhost:8001   # 8002, 8003 … for the next person
   VAF_HOST=localhost                  # only this computer (and the proxy) reaches it
   ```
4. **Running without being logged in**, as a systemd user service:
   ```ini
   # ~/.config/systemd/user/vaf.service
   [Unit]
   Description=Visual Agent Forge
   [Service]
   ExecStart=/usr/local/bin/visual-agent-forge
   Restart=on-failure
   [Install]
   WantedBy=default.target
   ```
   `systemctl --user enable --now vaf`, and once as administrator
   `sudo loginctl enable-linger <user>` so it starts without a login.
5. **A reverse proxy with a login** in front (Caddy, nginx, with e.g.
   Authelia): `anna.vaf.example.com` to port 8001 and so on, each person
   let through to their own VAF only. A subdomain per person is the safe
   choice (VAF behind a sub-path like `/anna` is not tested). Webhooks
   need `VAF_PUBLIC_URL` with that person's address.

**Several Ollama computers** for everyone: a balancer made for Ollama in
front of them, and `OLLAMA_HOST` pointing at it. Choose one that keeps a
conversation on one server (else each tool round reads the whole context
again) and passes everything through (log-probabilities for the reranker,
the System One API for decision steps). The embeddings model should then
stay on one fixed server, so the knowledge index does not mix vectors of
different builds; VAF cannot send it elsewhere yet (planned:
`VAF_EMBEDDINGS_HOST`). Until then, keep the embeddings model identical on
all servers (`ollama list` shows the same ID).

A routine that does steps 3 to 5 for one person is planned (`vaf setup
--service`, see the roadmap).

## When something does not work

| Symptom | What to do |
|---|---|
| Banner "Ollama does not answer" | Start Ollama; for another machine set `OLLAMA_HOST` in `~/VisualAgentForge/.env` |
| "Model … is not installed" | *Pull* in the banner, `vaf setup`, or `ollama pull <model>` |
| Mail tools: "… is not configured" | Add the `IMAP_*` / `SMTP_*` settings to the project's `.env` |
| A flow does not start ("mapping errors") | The consistency check lists the step and field; fix it in *Edit* |
| An agent stops mid-answer | Raise `num_ctx` in the agent's `options`, or `max_tool_turns` |
| A tool call waits | It needs your approval: *Approve* / *Reject* on the card |
