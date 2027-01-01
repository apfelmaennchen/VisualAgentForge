# Visual Agent Forge Roadmap

> Status: draft · Last update: 2026-10-05

This is the project-level plan. It groups the open work into workstreams and
suggests an order. Detailed plans live in their own files:

- Flows: [`flows_roadmap.md`](flows_roadmap.md)
- Flow triggers: [`triggers_roadmap.md`](triggers_roadmap.md)

---

## 1. Positioning (why the order below)

VAF is a **local-first, git-ops agent workbench** for people and small teams
who do repeatable knowledge work (research, proposals, reports, document and
mail processing) and cannot or do not want to send client data to the cloud.

| | Open WebUI | crewAI | OpenClaw | **Visual Agent Forge** |
|---|---|---|---|---|
| Built for | Chatting with models, alone or as a team | Python developers | Individuals, always-on assistant | Freelancers and small teams |
| Work is defined in | Chats, prompts, plugins | Code | Chat + skills; the agent decides | `.md` files (agents, tasks, skills, flows) + UI |
| Control | The user, message by message | Code | Autonomous | Explicit flows; agents act inside the steps |
| Knowledge | Built-in RAG, documents per chat or collection | Bring your own | Memory files | Built-in RAG over git-tracked folders |
| Traceability | Chat history | Limited | Limited | **Audit trail: file versions → knowledge → tools → output** |

Open WebUI is what most Ollama users already know: the better chat app
(model switching per message, regenerate/branch, users and roles, voice,
images). VAF does not compete there; it puts the models to work. Switching
models in VAF means switching agents, which is quick. The chat gaps that
matter for long work are in D2 (searching and compressing long histories).

What is already there and sets VAF apart:

- Everything is a file: agents, tasks, skills (`SKILL.md`), flows, knowledge
  folders. The UI edits those files and keeps comments and formatting.
- "Batteries included": 39 LLM-callable tools (mail, spreadsheets, PDF, OCR,
  web, OSM, generic API, knowledge search, memory, skills, sub-agents).
- Per-agent limits for tools and skills, per-step model choice, structured
  output (JSON schema).
- Sub-agents as a tool, so the LLM controls its own context (e.g. image
  analysis via OCR, sub-agent or both, steered by a domain skill).
- RAG: markitdown → custom chunker → sqlite-vec, hybrid search (vector +
  full text) scoped to sub-folders.
- Flows with run state, pause/resume/restart, a card editor and a consistency
  check before any LLM time is spent.

The gaps were less about features than about **operating and trusting** the
system: HITL, scheduled runs, an overview of what ran, a UI for the
knowledge base, and a consistent, reviewed code base. ✅ All of these are
done; what is left for trust is the full audit trail (F).

---

## 2. Decisions

- **Installation via uv.** Prerequisites are uv and Ollama;
  `uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git`
  installs the `visual-agent-forge` command (developers: clone + `uv sync`).
  A packaged installer is not planned for now.
- **No built-in scheduler.** Scheduled work runs through a CLI that cron,
  systemd timers or the Windows Task Scheduler call (workstream C).
- **Files remain the source of truth**; the database holds runtime state
  (sessions, jobs, runs, knowledge index) only.

---

## 3. Workstreams

### A. Flows: control flow and HITL

Details in [`flows_roadmap.md`](flows_roadmap.md). Summary:

1. ✅ **Condition and HITL steps**, strict native input resolver, replay of
   completed steps on resume.
2. ✅ **M2 rest:** declared flow `inputs:` with a start form, sub-flow node,
   loop error policy (`on_error`).
3. **M3 rest:** edit inputs & retry, skip with manual result. (✅ Approval
   gate per tool is done, see B.)
4. **M5 Dynamic sub-flows** (later).
5. **Several agents on a plan** (idea 2026-12-05, after the release; what
   Hermes Agent does with a Kanban board): a planner flow (plan, review,
   do, check) as an example pack first, then a board of card files with a
   folder trigger as an experiment, a board in the core only if that holds
   ([flows roadmap](flows_roadmap.md#several-agents-on-a-plan-what-vaf-can-already-do-idea-2026-12-05-after-the-release)).
7. **A loop gets one sub-session, like a sub-agent** (decided 2026-12-28,
   the first item after 2.0): all passes of a loop run in `<run>/<loop>`
   instead of one session per pass (`<run>/<loop>_<i>`), so
   `session_history: true` shows a pass the earlier passes (today only the
   earlier steps of its own pass, never the chat or the other passes).
   Files keep a subfolder per pass (`<run>/<loop>/<i>`), so parallel
   passes never overwrite each other. Needs: session and work folder
   apart (today `path_resolver` derives the folder from the session id;
   the file tools get the folder too), nested loops
   (`<run>/<outer>/<inner>`, files `<run>/<outer>/<i>/<inner>/<j>`), the
   run record, a pass's chat view, resume and review steps in loops; the
   docs say "history across passes only with `concurrency: 1`" (parallel
   passes write into one history). Old runs keep their sessions, no code
   for them. Memory needs nothing: private facts belong to the top-level
   session since 2026-12-28.
6. **A library of sub-flows** (plan 2026-12-07, after the release):
   small, tested sub-flows (research with checked sources, figures by
   script, a text draft, a check against the goal, task extraction) in an
   example pack, and the planner flow built on them; each measured, the
   planner against the chat with a small and a strong model
   ([flows roadmap](flows_roadmap.md#a-library-of-sub-flows-plan-2026-12-07-after-the-release)).

### B. Tool review and hardening — done

All 36 tools, `path_resolver`, the tool decorator and executor were reviewed
for path safety, robustness, English comments and tests (tests/test_tool_*.py,
test_path_resolver.py). Rules every tool now follows:

- Files only through `path_resolver`: reads from the session hierarchy or
  the knowledge folder, new files in the session folder, shared files are
  copied on write, no absolute server paths in tool output.
- Errors are raised (the executor flags them); arguments are validated and
  converted; `_` context parameters cannot be set by the LLM.
- A registry test fails for any new tool with a file-like parameter until
  its path rules are tested.

Security fixes found on the way: secrets via `generic_api_request` (now
host-bound through `<VAR>_HOSTS`), arbitrary files as mail attachments,
IMAP ID ranges (`1:*`), skill limits only in the prompt, cross-session
reads in PDF/OCR/sub-agent tools, agent/task ids with `../`, web tools
reaching localhost and the local network (now public hosts only, checked on
every redirect; a project allows local services with
`ALLOW_PRIVATE_HOSTS=<host>`), project slugs with `../`, an unauthenticated
project list and `.env` values in `/projects/resolve`.

Follow-ups:

1. `docs/developer/writing-tools.md` describing these rules.
2. ✅ Knowledge search quality: the full-text part searched the whole query
   as one phrase and kept arbitrary matches; now significant words (OR,
   BM25), best matches first, a larger candidate pool for RRF.
   Later (2026-10-02): weak keyword hits cut, substring (trigram) full
   text for compounds, the embeddings' query instruction, 260/320-token
   chunks, and ✅ `vaf knowledge eval` to measure the search with known
   questions (next: a set of questions over more documents, then decide
   whether Rerank becomes the default and whether agents rerank too).
3. Verify the OSM tools against the live services (Nominatim, FOSSGIS
   routing); the sandbox could not reach them.
4. ✅ Approval gate for sensitive tools: `@ollama_tool(requires_approval=...)`,
   per-agent `approval_required` / `auto_approve`, waiting in the job worker,
   approval card in chat and flow run view, decision kept in the history.
5. Idea (from Row-Bot, 2026-11-11): approval levels with a fixed floor.
   Today an agent's `auto_approve` can waive any tool's approval. Levels
   per agent or flow (*block*, *ask*, *auto*, perhaps *auto with a
   reviewer model*) plus a short list that asks on every level and that no
   agent file can waive: e.g. writing a skill or agent file, changing
   `.env`, deleting. Documented in `concepts/tools.md` as "never without
   you". Decide whether the gain is worth a second approval concept next to
   `approval_required` / `auto_approve`.
6. Idea (from Row-Bot, 2026-11-11): secrets in the system keyring
   (Windows Credential Manager, macOS Keychain, Linux Secret Service, via
   Python `keyring`) instead of in plain text in the project's `.env`.
   The `.env` would name the secret (`IMAP_PASSWORD=keyring:imap`), the
   key itself stays out of the project folder, its backups and git. Open:
   headless servers without a Secret Service (then the `.env` as today),
   the CLI on such servers, and how the settings page enters a secret.

### C. CLI for headless runs — done (first version)

`vaf` (src/visual_agent_forge/cli.py): `projects`, `flow list/check/run/runs`,
`knowledge reindex`; exit codes 0/1/2/3/4, `--json`, lock per flow + session,
approvals asked in the terminal or rejected when unattended. Open: `job run`
(single agent/task), live progress of CLI runs in the UI (another process).

Original plan:

A `vaf` command next to the app, so cron and scripts can use VAF without the
UI and without a scheduler of our own.

```text
vaf flow run <flow> [--project P] [--session S] [--input key=value ...] [--inputs-file f.json]
vaf flow check <flow> [--project P]
vaf flow runs [--project P] [--status failed]
vaf job run --agent A --task T [--input key=value ...]
vaf knowledge reindex [--project P] [--folder F]
```

- Runs **in-process** (same executor, same SQLite), so CLI runs show up in the
  UI and the dashboard like any other run. SQLite in WAL mode for the
  UI + CLI in parallel.
- Runs the consistency check first; exit codes for cron (`0` ok, `1` failed,
  `2` check failed, `3` waiting for input).
- A lock per flow + session prevents overlapping cron runs.
- A run that reaches a HITL step stops in `awaiting_input` and is continued
  in the UI (depends on A/M3).
- Output as a readable run report (text/Markdown) or `--json`.

### D. UI

1. ✅ **Dashboard:** one page for what is running, what ran and what waits
   (`GET /api/v1/dashboard`, `frontend/components/dashboard.py`):
   - ✅ Recent flow runs and chat jobs (also from the CLI) with status,
     progress, duration and error, filterable, opening the run or chat.
   - ✅ Review steps and tool approvals waiting for a person, with a badge
     in the sidebar.
   - ✅ Failed flow runs: retry at the failed step (resume).
   - ✅ Tokens and time per agent / model from the turn telemetry.
   - ✅ Log view (Activity | Log) of `~/VisualAgentForge/log/vaf.log`; the
     dashboard is an icon beside the project selector.
   - Open: live progress of CLI runs (another process), cost per flow run,
     charts over time, approve/reject directly in the dashboard.
2. ✅ **Knowledge UI** for the RAG system (`frontend/components/knowledge_ui.py`,
   [concepts/knowledge.md](../concepts/knowledge.md)):
   - ✅ Files per folder with index status (indexed, changed, not indexed,
     failed, not supported, deleted), chunks and last indexing; *Update
     index* (incremental, removes deleted files) and *Rebuild* per folder
     with progress.
   - ✅ Search playground: the tools' hybrid search with the vector and
     full-text rank and the RRF score per hit, opening the chunk.
   - ✅ Chunk viewer per file in the inspector column.
   - ✅ Upload and delete files, new/delete folder in the folder selector.
   - Open: moving/renaming files, chunk settings per project, detecting an index
     built with another embeddings model.
   - **Page numbers per chunk** (idea 2026-12-30, after the release;
     asked on Reddit for going back to a page of a long PDF): today a hit
     names the file and its headings, not the page. The pages are there
     while a PDF is read (`file_text.py` takes it page by page), and
     `clean_pdf` joins them into one Markdown text before the chunker
     sees it; running headers and footers, where printed page numbers
     sit, are removed. The way: a marker per page when joining (e.g.
     `<!-- page 12 -->`, kept through the cleanup), the chunker keeps a
     chunk's pages ("12" or "12–13") beside its `header_path` and strips
     the markers from the text; the index stores them, search hits and
     the chunk viewer show them, an agent can open that page with
     `analyze_pdf_file`. To decide: the PDF's page index (what a viewer
     shows) or the printed number (front matter in roman numerals, a
     book starting at 15); the index is simple and always there. Other
     formats with pages (presentations: slide numbers) could follow.
   - **Duplicates in the knowledge base** (idea 2026-12-30, after the
     release): today nothing finds them. The index tracks a file by path,
     size and modification time (to skip unchanged ones), so the same
     content under two names (`paper.pdf` and `paper (1).pdf`, a PDF and
     its Markdown copy) is indexed twice; *Collect sources* drops
     duplicate URLs only among one run's hits, not against what is
     already there; the search shows the same passage from two files as
     two hits, which take two places of the results, and a dossier can
     count one source twice. Three steps, each on its own:
     1. a hash of the converted text per file in the index; the
        knowledge view marks "same content as …", a person decides what
        to delete;
     2. the search merges equal chunks of several files into one hit
        with all the file names;
     3. *Collect sources* checks a URL and the content against the
        knowledge base before it saves.
     Near-duplicates (two versions of a paper) a hash does not find; that
     would need similarity over the vectors, much more work.
3. **Further UI elements** (collect here):
   - ✅ Start form for declared flow inputs (A/M2), ✅ HITL panel (A/M3).
   - ✅ Tasks view (run a task like a flow step), task as prompt in the
     Workbench. ✅ Agents view alike (try it / write it, → Agent inspector).
   - ✅ Sidebar grouped *Forge the Agents* (Workbench, Agents, Tasks),
     *Temper the Engine* (Skills, Knowledge), *Unleash the Crew* (Flows);
     the start page is the last view, never the dashboard.
   - ✅ Skill inspector and Skills view. ✅ Agents, Tasks and Skills share
     one pattern: a Run / Edit switch like in Flows; Edit talks to a builder
     (`vaf_builder`, created on first use, or one of your own), "→ … inspector"
     takes a file from any chat answer, *Include … file* sends the edited
     file along (Edit only). Open: the skill folder's other files
     (templates, reference material) in the inspector.
   - Editor for a task's `output_schema` (today typed as YAML).
   - ✅ Tool picker with explanations in the agent inspector; tool categories in `@ollama_tool`.
   - ✅ Skill picker with descriptions, tags and an instructions preview.
   - ✅ Flow result in the inspector, `output:` in the flow file.
   - Tools overview: which tools exist, which agents may use them.
   - **Memory view** (after the release; idea 2026-11-17): the project's
     memory facts as a list (key, value, shared or which agent's private
     one, when stored), with delete and edit, so what Trico keeps about
     you is seen without asking him. Today only the agents' memory tools
     show it.
   - **One VAF per person, installed by a routine** (after the release;
     2026-11-17): `vaf setup --service` for the person running it picks a
     free port and writes `VAF_API_URL` into their `.env`, creates and
     starts the systemd user service (on Windows and macOS what fits
     there), and prints a Caddy and an nginx snippet for the administrator's
     reverse proxy with login. Today these are manual steps
     ([getting started](../getting-started.md#several-people-on-one-computer)).
     Separation inside one VAF (logins, project rights, a sandbox for
     scripts) is not planned: the operating system separates people better.
   - **Keeping model calls** (idea 2026-11-17): *What the model got* shows
     an answer's last model call from memory only (the newest 200 answers,
     gone after a restart). A project setting like `RECORD_SYSTEM_PROMPTS`,
     e.g. `RECORD_MODEL_CALLS=true`, could keep the whole call with the
     turn for later (a test series, a flow run to look into next day). Off
     by default: a call holds the whole conversation and its tool results.
   - **Small screens** (after the release; seen 2026-11-22 on a laptop,
     about 1,900 px wide at 150 % scaling): the inspector's header buttons
     overlap (the download icon over the "AGENT" label, the refresh icon
     over *Flows*), the sidebar scrolls sideways and cuts the logo, the
     builder selector is cut to "vaf_b…". To check: the inspector header
     wrapping to a second row or moving rare buttons into a ⋮ menu, the
     sidebar narrower (icons only below a width), the chat and inspector
     columns' minimum widths; a Playwright pass at 1,280 × 720 and at 125 /
     150 % scaling. Until then the browser's zoom helps: at 80 % that laptop
     shows everything right.
   - **Flow steps in the agents' history** (after the release; 2026-11-23):
     script, tool and decision steps are turns of the session and shown in
     the Workbench, but the history sent to a model leaves them out (agents
     find them with the session history tools). In a shared session (a
     mail trigger with `session: trico`) Trico would see that a tool step
     sent his answer. Then as tool calls in the history, so a tool step
     that read outside content counts as outside content
     (`external_results`), and a long result shortened like an agent's.
   - **A history strategy per agent** (after the release; idea 2026-12-04):
     since 2026-12-04 the history moves in steps for Ollama's cache (5 to 9
     turns). An agent setting (e.g. `history: steps | sliding | summary`)
     could choose: `steps` (now), `sliding` (always the last N, cheaper in
     context, every prompt read anew), `summary` (at each step a model call
     writes a summary of the turns that drop out, kept as the history's
     first part until the next step). It matters for chat agents (Trico,
     the general agents); agent steps of flows mostly run as single calls
     without history. Measure first: Prefill pace and answer quality in
     long chats with the current steps.
   - Drag & drop for flow steps (optional; up/down exists).
   - Group loop sub-sessions under their parent in the chat session list.
   - Idea: a **UI agent** in the chat that does what the UI does (create an
     agent, start a flow, look up a run) through dedicated tools with the
     approval gate, never through raw HTTP calls to the local API.
4. ✅ **Clean-up:** `ChatUI` uses the shared `LiveStepsView` instead of its own
   live rendering; the unused `stream_renderer.py` is removed.
5. **Delete a project** (idea 2026-12-11, after the release): today neither
   the UI, `vaf` nor the API can remove one; by hand it is the folder plus
   its entries in `projects.json` and `project_keys.json`, and a folder
   deleted alone leaves the project in the selector. Wanted: `vaf project
   delete <slug>` and an entry in the project menu, with a confirmation
   that has the project's name typed, archiving by default (the folder to
   `~/VisualAgentForge/archive/`, as sessions can be archived) and
   deleting only on request; not the active project of a running run or
   trigger.

### D2. Model robustness (from testing with local models)

- ✅ Object/list arguments sent as JSON strings are decoded (qwen).
- ✅ Incremental turn history (a stopped or crashed turn keeps its steps)
  and the append-only `tool_calls` log (`vaf tool-calls`).
- ✅ Turn limits: `max_tool_turns` counts tool rounds (the default applies
  to agent files without it); reaching the limit shows a notice and the
  model answers without tools (never blank); an identical call right after
  itself is not run again, two such rounds end the loop
  (`tests/test_turn_limits.py`). Open: per-model defaults.
- Long sessions (gaps next to chat apps like Open WebUI):
  - ✅ **Search the session history**: `session_history_search` (words,
    turn numbers, dates; each turn compressed to a few lines) and
    `session_history_read` (a turn in full, with neighbours). Open: a
    search box in the Workbench.
  - ✅ **Short history by default**: the model gets the last
    `VAF_HISTORY_TURNS` (5, was 10) turns, older tool results shortened,
    and a note when older turns exist. Open: summaries by the model
    (the compression is shortening, nothing is summarized away).
  - **Ollama's cache across turns** (measured 2026-10-05, Strix Halo,
    `vaf bench` model calls): within a turn each call reads only what is
    new; the first call of the next turn read the whole previous turn
    again (12b: 12 s instead of well under 1). ✅ The history gives a
    round's tool calls back as one assistant message, as the model saw
    them, and leaves earlier thinking out when the agent says
    `include_thinking_history: false` (it was sent anyway). ✅ Older tool
    results are shortened only when the earlier turns fill more than
    `VAF_HISTORY_CONTEXT_SHARE` (half) of `num_ctx`, oldest turn first, to
    outlines (first line, headings, list lines, JSON keys) instead of the
    first 500 characters (2026-11-11: Trico read a cut `list_flows` as
    complete and named two of fourteen flows). Open: the sliding window
    of `VAF_HISTORY_TURNS` changes the history's start every turn once a
    session is longer, so Ollama reads it again anyway; a window that moves
    in steps (drop several old turns at once) would keep the cache.
  - **Prewarm the cache after a turn** (idea, 2026-10-05): with
    `include_thinking_history: false` (gemma4's guidelines: earlier
    thinking stays out of the history) the next turn's history differs
    from what the model saw during the turn, so the first call of a
    follow-up reads the previous turn again (12b on the Ryzen: about
    10 s). Instead, right after an answer, while the user reads, VAF sends
    the history as the next turn will have it to Ollama with
    `num_predict: 1`; the follow-up then reads only the new question.
    - A setting `VAF_PREWARM_HISTORY` (off by default until measured) and
      only for chats (a flow's next step has another agent or prompt);
      only for agents with `include_thinking_history: false` (with
      `true`, e.g. qwen3, the history already is what the model saw).
    - Not when another job waits for the model (job slots): the prewarm
      gives way, it never delays real work; a job that takes the model in
      between makes it useless, which costs nothing but the GPU time.
    - The same history builder as the real turn (one function), or the
      cache does not match; measured with `vaf bench` (prompt 2's first
      call) and in the chat's telemetry.
- **Debug mode: the exact requests to Ollama** (idea, 2026-10-06). What
  reaches the model is built from the agent file, the history (shortened
  results, thinking left out, rounds), the skills' summaries and a few
  texts the code adds (the tool limit's announcement, the note on older
  turns). The bugs found on 2026-10-05 sat exactly there. Rather than a
  view that rebuilds the request (and could differ from it), VAF writes
  the request itself, right before it goes to Ollama:
  - `VAF_DEBUG_REQUESTS=true` (off by default: only when looking for a
    problem), one JSON line per model call in
    `~/VisualAgentForge/log/requests/<date>.jsonl`: time, job, session,
    agent, model, options, `think`, messages, tool names, and with the
    answer's telemetry (prompt tokens, prefill seconds) on the same line.
  - Every call that goes to a model: the agent loop, sub-agents, flow
    steps, reranking, decisions, `vaf bench` (its report could point to
    the lines of its run).
  - Tool descriptions once per file and agent (by hash), not in every
    line; images as name and size, not as base64.
  - The log holds what the agent read (mails, documents): it stays on
    this computer, files older than `VAF_DEBUG_REQUESTS_DAYS` (7) are
    deleted; API keys never reach a prompt, so none reach the log.
  - Later, if it proves useful: the telemetry under an answer links to
    its lines ("Requests of this turn").
  - Already there as mid-term memory: the memory service
    (`memory_store_fact` / `memory_retrieve_fact`), facts that outlive a
    session.
- *Build a flow* with weaker builders (after the release; from the bench
  runs of 2026-11-10, see the
  [model benchmarks](../reference/model_benchmarks.md#flow-builders-compared)):
  - **A warning of the trial starts a correction too**, not only an
    error: "loop 'x' had nothing to go over" is nearly always a script
    that reads a result wrongly. `qwen3-coder`'s *sources* flow ended with
    exactly this warning and was not corrected (no page got through).
    `muse-glimmer`'s *minutes* flow too (2026-11-11): its scripts read the
    loop results keyed by the step's id, the mail loop had nothing to go
    over, the warning said so.
    The correction gets the warning as its problem; a flow whose only
    warnings remain after the last round ends as today.
  - **An answer without a flow file gets a pointed reply**: when the
    answer is prose (an announcement, "I've created a complete flow …", a
    summary) and has no code block with a frontmatter, the correction is
    told so plainly ("your answer described the flow; answer with the file
    only, a ```markdown block starting with ---") instead of the check's
    "Field required". `nemotron-3.5-lightning` and `qwen3-coder` lost
    whole builds to rounds of announcements.
- **The builder looks things up** (idea, 2026-11-13): local models
  misremember command-line options (`ruff check --output-format=json`),
  API endpoints for `generic_api_request` and library calls in scripts.
  The trial runs a draft's inline Python functions (and its read-only
  tools) for real before the person has read it; commands and files in
  `scripts/` only stand in as samples, but Python can start any program
  (`subprocess`). A page read during research could plant such a line,
  and research plus the automatic trial would let a web page run code
  here. So in two steps:
  1. `knowledge_search` for `vaf_builder` first: the person puts the docs
     they want into a knowledge folder (e.g. `knowledge/dev-docs`, a docs
     page with `knowledge_add`); sources they chose, little context.
  2. Then `websearch` and `scrape_website`, with the trial asking first
     once outside content was read in the round (the existing
     `approval_after_external`, as `memory_store_fact` has it): "the draft
     was written after reading web pages (…); run its scripts now?", with
     the choice to read it first or try the scripts with samples only.
  Short pages (`max_chars`, the builder has 64k), and the prompt says to
  look up only an option or API it is unsure of. Until then: give the
  details in the request; models take them over reliably.
- **Open a run from the chat** (2026-11-11): a flow started from the chat
  (`start_flow`) runs in the background; the user finds it only through
  *Flows* in the sidebar. A button *Open run* under the `start_flow`
  call jumps to the Flows view with this run, and a review it waits for
  could show in the panel beside Trico's chat (with a link to the run).
  Trico had told the user to watch the flow "beside the chat", where it
  never shows (the tool's answer now says where to look).
  - **The chat shows the news at once** (2026-11-13): when the run stops
    or waits for a review, a notice appears in the chat that started it
    ("⚑ Collect sources waits for your review → open run"), without an
    agent turn: the chat listens to the project's events anyway (a job
    started, what waits changed; 2026-11-23), a notice would be one more,
    and the note is stored already (today the agent tells it only with the next message; Trico
    had promised "I'll report back", which an agent cannot).
  - **A link to the run in the answer**, like the dashboard's rows: a chip
    under the `start_flow` call (built from the tool's result, not written
    by the model, which would mangle the ids) opens Flows with this run,
    as the dashboard's `open_target` does.
  - **The result beside the chat** (2026-11-13): a chip *Show result*
    under `start_flow` and `get_flow_run` opens the run's result in the
    panel beside the chat, as Markdown with its documents, like the Flows
    view's result. Needs the result view taken out of FlowUI
    (`render_result`), so the chat can use it.
  - Built as one package, the three serve the show case: start a flow from
    Trico, follow it, see its result beside the chat, discuss it with him
    (`get_flow_run` with `start` and `step`), start it again or change it.
- **A search strategy for *Collect sources*** (idea, 2026-11-15): today
  one list of queries, written by the agent that starts the flow, and one
  general web search (`ddgs`), which favours coaching blogs. In this order:
  1. **Plan the queries in the flow**: a first agent step derives them
     from the topic: sub-questions (definition, methods, research,
     critique), neighbouring terms and synonyms (calling, vocation,
     purpose, meaningful work, job crafting), both languages, kinds of
     source (study, review, open access full text, `filetype:pdf`).
     `queries` becomes optional.
  2. **A second round from the first results** (snowballing): terms,
     models and authors the best-rated pages name, and sub-questions with
     few hits, give follow-up queries; known URLs are dropped. Two fixed
     rounds work in a flow today (a loop runs over a list; there is no
     "while it brings new pages").
  3. **OpenAlex as a second source** of open-access papers, as a tool of
     its own (✅ the tool `openalex_search`, 2026-11-15; open: a step in
     *Collect sources* that uses it: reusable in chats and flows, the
     parameters that worked fixed in code instead of in every prompt:
     phrase search in title and abstract, open access only, a year from,
     lean fields, the PDF link first; an optional `OPENALEX_API_KEY` in
     the project's `.env`, sent only to api.openalex.org; a `data_note`
     with the fields for flows) (no key needed;
     tested 2026-11-15 in the Workbench with `generic_api_request`): the
     pattern that worked is `filter=title_and_abstract.search:"career
     calling",is_oa:true,publication_year:>2014`, no sort by citations
     (with `search` and that sort it returned GPT-3 and LaMDA), a lean
     `select` without `primary_location` (14,000 tokens for ten hits with
     it, 8,800 without). 278 papers on the phrase, all ten shown on topic.
     For the link take `best_oa_location.pdf_url` before `oa_url`: an
     `oa_url` was a PDF (now readable, `scrape_website` reads PDFs), an
     OSF page built by JavaScript (no text) or a publisher's DOI page that
     refused the download; for such a paper a web search for its DOI found
     a free copy in a university repository. OpenAlex asks AI agents in its
     answers to request a key with the user's e-mail: the framing as
     outside content kept the agent from it; a key goes into the project's
     `.env` (`OPENALEX_API_KEY`, `…_HOSTS=api.openalex.org`) by hand.
  Measured like the builder bench: the same topic with the old and the
  new flow, counted useful pages, papers and duplicates.
- **A bench for Trico** (idea, 2026-11-13): whether a change to Trico's
  file, a skill or a tool's answer helps showed only in single chats
  (one fresh session read and quoted correctly, the next counted sources
  from the start of a result). Like `vaf bench-build`: a stored flow run
  (e.g. a *Synthesize documents* dossier), a few fixed questions with
  facts to check ("which sources are left out without a reason?", "which
  with a reason?", "what does source X say?"), each asked three times in
  a fresh session, scored by code against the run (names found, names
  wrong, tool calls, rounds). A rule that a model follows only sometimes
  shows as such; prefer putting information where the model cannot miss
  it (a tool's answer, the note) over another line in the agent file.
- **Many sources, one dossier** (idea, 2026-11-13): *Synthesize
  documents* writes the dossier in one call from all overviews; with 22
  pages (11,600 tokens in) gemma4:12b wrote 1,700 tokens and left 8
  sources out, many of them saying what others said. A step that groups
  the sources by theme first (a script on the overviews' headings, or a
  model call with the list of titles), then a dossier section per theme,
  then the sections joined: each call sees fewer sources and cites more.
- ✅ ***Collect sources* finds less noise** (done 2026-11-13: the inputs' descriptions say what a good topic and query are, `list_flows` passes them to Trico; `rate_source` sorts out what the topic excludes, other senses of the word, dictionary entries; a run with the topic "Berufung" alone had kept church pages) (from a run Trico started,
  2026-11-11: 17 broad queries, 79 pages rated, 70 kept; among them a
  dictionary entry, professorial appointments at a university and
  pastoral pages for "Berufung", and many coaching blogs):
  - **Trico writes specific queries**: the `run_flows` skill (or the
    flow's input description, which `list_flows` passes on) tells him to
    add what makes articles likely ("study", "research", "open access
    full text", the field) and to leave out bare "how to find …" queries,
    which find blogs.
  - **The rater sorts out pages that only share the word**: the task
    `rate_source` names dictionary entries, job and appointment pages,
    and pages using the word in another sense (church, law) as `other`
    and not useful, and blogs without sources as useful only when they
    add something. Measured against this run's 79 pages before and after.
- *Stop* during a long prefill (checked 2026-11-11): while the model
  writes, *Stop* closes Ollama's connection within one token and Ollama
  stops; while it still reads a long prompt (no token yet), the job's
  thread waits in the HTTP call, so the GPU works on until the first
  token (a minute or two for long inputs). The same for the JSON answer
  after a tool loop (not streamed). The UI shows *stopped* at once and the
  answer is dropped. A fix closes the connection from outside (the job's
  stop closes the orchestrator's response); it touches the ReAct
  orchestrator, so with tests and only if long prefills prove annoying.

### D3. Offline mode (data protection)

- ✅ Indexing needs no network (no tokenizer download from Hugging Face).
- A switch `VAF_OFFLINE=true` that blocks every outbound connection in one
  place: web tools (`websearch`, `scrape_website`, `download_file`,
  `generic_api_request`, OSM), cloud models, model pulls; the tools say
  why instead of failing on the network. Plus a list in the docs of every
  connection VAF can make.

### D4. Several Ollama servers

Not a bigger model, but more small ones in parallel: a Mac mini, an old
gaming PC and the laptop each run an 8B model, and VAF spreads the work.
Parallel work exists already (flow loops with `concurrency`,
`vaf_knowledge_analyzer` handing chunk windows to helpers, several chats); with
one Ollama it only queues. It suits the concept: one server process, so
the process knows every server's load without any coordination, and the
job places (`VAF_MAX_PARALLEL_JOBS`) already limit how many turns run.

Small in code: the model is called in three places (`react_orchestrator.py`,
`ollama.Client()` per turn; `embeddings.py`, `ollama.embed`; `reranker.py`,
`ollama.chat`), model lists and pulls in `setup_check`, `model_setup` and
the dashboard. All get their server from one module.

- **Setting:** `VAF_OLLAMA_HOSTS`, e.g.
  `http://gpu-box:11434 [4], http://mini:11434 [1]` with each server's
  capacity (its `OLLAMA_NUM_PARALLEL`); without it `OLLAMA_HOST` as today.
  Pinning in the list, not in agent files (agents stay portable), e.g. the
  vision model only on the machine with the big GPU.
- **Route per turn, not per call:** a ReAct turn sends its growing context
  several times; on the same server Ollama reuses the part it has
  processed and keeps the model loaded. A session prefers the server of
  its last turn.
- **Choice:** servers that have the model (`/api/tags`), then those where
  it is loaded (`/api/ps`: no load time), then the fewest calls running
  relative to capacity.
- **Places:** the job places become the sum of the servers' capacities; a
  turn waits for a place on a server that has its model.
- **Embeddings must match exactly:** vectors of different builds of a
  model cannot be compared. Embeddings run on servers with the identical
  model digest (from `/api/tags`), else on one fixed server; the index
  records the digest that built it.
- **Failover:** the conversation lives in our messages, not on the
  server: a server that does not answer is marked down, the call goes to
  the next one, checked again later.
- **Visible:** the dashboard lists the servers (up, models, calls running,
  capacity); a turn's telemetry names its server.
- **Security:** Ollama has no login: servers in your own network only,
  documented.
- **Not a proxy:** LiteLLM balances Ollama too, but as a service of its own
  translating to the OpenAI format (`think`, `format`, `options` would
  have to survive it); small Ollama proxies know nothing about loaded
  models or our places. Built in, it is about 200 lines.
- **Several VAFs, one pool of Ollama servers** (2026-11-17): with one VAF
  per person ([getting started](../getting-started.md#several-people-on-one-computer)),
  no VAF knows the others' load, so the routing above does not reach. A
  balancer in front of the servers sees every request: `OLLAMA_HOST`
  points at it, no code in VAF. Candidates made for Ollama: Travis, Olla,
  OllamaFlow (not checked). Before one is recommended, check:
  - does it keep a conversation on one server? A ReAct turn sends its
    growing context several times; on another server the whole context is
    read again (10,000 tokens: 30-40 s at 250-330 tokens a second).
    "Prefers a node with the model loaded" is not enough when two have it;
  - does it pass everything through: `think`, `format`, `options`, token
    log-probabilities (the yes/no reranker), the System One API (decision
    steps)?
  - its licence, its source, how it is installed (`curl … | sh`?).
- **Model pools in the [VAF Router](../reference/router.md)** (idea
  2027-01-01): one model name on several servers, e.g. `qwen4-gufo` on two
  machines, and the router spreads parallel runs across them. The router
  would be the balancer of the point above, with no code in VAF.
  - Not in turn: by the start of the conversation. A hash of the messages
    up to the first one that differs between conversations (the system
    prompt alone is the same for every step of a flow) chooses the server;
    every later round of the same conversation starts alike and lands on
    the same server and its cache. VAF sends no session id, and needs none.
    vLLM's router does something similar (prefix-aware routing).
  - A server down: its conversations move to another and are read there
    once more (the failover above); marked down, checked again later.
  - Chat only: embeddings stay on one server (vectors of different builds
    must not mix, see below).
  - Worth it only with a second machine serving the same model; until then
    one line per model in `router.toml` is the clearer setup.
- **A local Gufo started on demand by the VAF Router** ✅ (idea 2027-01-01,
  built the same day; [router](../reference/router.md#a-local-gufo-ollamas-feel-gufos-speed)): a `gufo` model without `url` is one the router runs
  itself, so a local Gufo behaves nearly like Ollama:
  ```toml
  [models.qwen4-gufo]
  kind = "gufo"
  gufo_model = "qwen4-35b-a3b-q4"   # no url: the router starts it
  context = 131072
  ```
  The first request starts Gufo's container (what `scripts/gufoctl` does,
  as Python in `vaf_router`: a port of its own, waiting for `/ready`,
  reported to VAF as `load_duration`); a request for another local Gufo
  model waits for running requests, stops the one loaded and starts the
  other; after an idle time the router stops it. One local Gufo at a time
  (one GPU); no commands in the file.
  - Local means Gufo's home, the Ryzen AI Max (Strix Halo) on Linux with
    podman; the container is a requirement. Everything with a `url` (a
    Gufo on another machine, `openai`, `llama-server`) and Ollama stay as
    they are, on any system.
  - Ollama stays required: embeddings, small models, vision; the
    heavyweights run on Gufo.
  - Before starting Gufo, Ollama's chat models are unloaded
    (`keep_alive: 0`, the embedding models left alone), so that one
    heavyweight at a time holds (Gufo's Qwen4 with 28.8 GB and
    Ollama's `qwen4` with 22 GB left about 5 GB of 61 GB).
  - The first call waits for the load (about 7 s for Gufo's Qwen4, a first
    download far longer); several requests while it starts trigger one
    start only; parallel runs with two local Gufo models would switch
    back and forth (as Ollama with one model at a time).
  - The NPU through the router ✅ (2027-01-01): `kind = "flm"`, FastFlowLM's
    OpenAI API with context and capabilities from `/v1/models/{id}` and its
    times from `usage`; `flm serve` without a model loads on demand itself,
    and without `url` the router starts and stops that `flm serve`.
    Tool calls stream by index per its docs, still to check for real: in
    November only Lemonade got tools through, FastFlowLM's own Ollama
    endpoint dropped them
    ([model benchmarks](../reference/model_benchmarks.md#the-npu-fastflowlm-through-lemonade-2026-11-21)).
- **`VAF_EMBEDDINGS_HOST`** (small, after the release unless needed
  sooner): the embeddings model on a server of its own, by default
  `OLLAMA_HOST`, e.g. the local Ollama while chat models go through a
  balancer. A balancer would mix vectors of different builds into one
  index; an embeddings model is small enough for any computer. Today
  `embeddings.py` calls Ollama at `OLLAMA_HOST`; the setting needs a
  client with its own host there and in the model check (`setup_check`).
  Together with it, **a fingerprint of the embeddings build** (2026-11-17):
  the index knows its model's name and vector length (a change of either
  rebuilds it), not its build (another quantisation or version under the
  same tag, e.g. on another server). A stored model ID cannot tell: the
  embed answer names neither server nor digest, and behind a balancer
  `/api/tags` reaches some node, not the one that answers. Instead the
  index keeps the vector of a fixed probe sentence; every batch carries
  the probe as one more input (1 of 32), and a probe vector that differs
  means another build: the batch is dropped with a clear message instead
  of mixed into the index (search queries alike). Open: the threshold;
  the same build on CUDA, Vulkan or CPU gives a similarity of about
  0.9999, another quantisation less: measure it (e.g. `qwen3-embedding:4b`
  in two quantisations). With one Ollama, today's usual case, it cannot
  happen: after the release.

### D4b. A second engine: the NPU and the CPU (idea 2026-11-21, after the release)

A server that runs day and night has more than its GPU: the NPU of a
Ryzen AI Max (XDNA 2) and the CPU's cores sit idle while the iGPU serves
the chat. Use what is there: work that does not hurry runs there, around
the clock, at little power, and hands its result to a flow on the GPU
(a `mail`, `folder` or `after` trigger, or a sub-flow).

What the NPU does today ([model benchmarks](../reference/model_benchmarks.md#the-npu-fastflowlm-through-lemonade-2026-11-21),
FastFlowLM through Lemonade, a 12B): it writes about 6 tokens a second
(the iGPU 41–46), reads about 300 (the iGPU 1,000–1,500), 1.7 s per call;
tools only through Lemonade, without streaming. So: **short output, no
hurry**; nothing interactive.

- **Sorting mail** (the first pilot): the mail trigger, a small model on
  the NPU gives one label (invoice, request, newsletter, urgent): a short
  prompt, a few tokens, 3–5 s a mail, the GPU untouched; only what
  matters goes to a flow on the GPU that drafts a reply.
- **Embeddings while indexing** (the biggest gain, once FastFlowLM's
  `embed-gemma` is right again: a regression since v0.9.45): only reading,
  32 passages in 7.8 s against 9.5 s on the iGPU, the iGPU free while a
  book is indexed. With `VAF_EMBEDDINGS_HOST` (D4).
- **Sorting documents:** a folder trigger for scans, OCR on the CPU, the
  NPU names kind, date and sender (short JSON); checking an invoice goes
  to the GPU.
- **Work at night with much writing:** summaries of newly collected
  sources (the per-document summaries of *Synthesize documents*): about
  50 s per 300 tokens, a hundred in an hour and a half; in the morning
  the GPU is free for the dossier. Also a long chat's history summary
  (`vaf_session_summarizer`) after the conversation.
- **Audio:** transcription before a summary on the GPU; Lemonade's
  Whisper uses the NPU only on Windows, on Linux whisper.cpp runs on the
  CPU, the third engine.
- **Not for it:** Trico, the builder, anything a person waits for; a
  check of every tool result (the 1.7 s per call add up).

What VAF needs:

- **A host per agent or model** (the core; D4's `VAF_OLLAMA_HOSTS`
  pinning, or a host named in the setting for a model): an agent such as
  `inbox_classifier` runs on the host *npu*. Lemonade speaks Ollama's API
  (`/api/chat` with tools, `/api/embed`).
- **One at a time:** the NPU queues requests (FastFlowLM's log: "NPU
  busy, request queued"); flows on it run one after another, Lemonade
  ends a backend call after 10 minutes.
- **Check before a pilot:** structured output (`format` with a JSON
  schema, used by classifying steps), `think`, the context size (Lemonade
  sets it at load, not per request), and that the telemetry copes without
  timings (`vaf bench` does).
- **Intel NPUs** (low priority, a look when an Intel device is at hand):
  Ollama does not use them; OpenVINO GenAI runs language models on the
  NPU (Core Ultra, from Meteor Lake; older Intel CPUs have none).
  [NoLlama](https://github.com/aweussom/NoLlama) (one maintainer) serves
  Intel NPU, Arc GPU and CPU with Ollama's API, so VAF could talk to it
  like to Lemonade: measure it with `vaf bench` (`OLLAMA_HOST` on it).
  Reports so far: small models slow on the NPU (Lunar Lake, a 1B model at
  2 tokens a second), speech recognition (Whisper) its real use.

### D4c. The OpenAI API as a second backend, chosen per agent (2026-12-30: first after the release)

**2027-01-01: built outside VAF instead, as the [VAF Router](../reference/router.md)** ✅
(a server speaking Ollama's API in front of OpenAI servers and other Ollamas,
chosen by the model name; the orchestrator unchanged). What follows was the
plan for a translator inside VAF; most of it is what the router does. Still
open: a recorded stream of a real Gufo for the tests, `/api/ps` for routed
models, reranking with `/v1/rerank`.

Today every agent talks to Ollama. Many engines speak only the OpenAI API
(llama-server, LM Studio, vLLM, Gufo, cloud providers), and some are much
faster on a given machine: on the Ryzen AI Max, Gufo read the same agent
turn about three times as fast as Ollama and wrote about two and a half
times as fast ([model benchmarks](../reference/model_benchmarks.md#gufo-against-ollama-2026-12-30)).
The idea: an agent names its backend, Ollama stays the default; not one
engine built in, but the API.

- **In the agent:** e.g. `backend: openai` beside `model:`; without it
  Ollama as today. The servers' addresses as app settings in `config.py`
  (`VAF_*`); a key from the environment, never logged. D4's host per
  agent and D4b's second engine would use the same choice.
- **Visible, not silent:** what one backend has and the other has not is
  said. Ollama's `options` (`num_ctx`, `num_gpu`, `draft_num_predict`)
  and `keep_alive` do not exist on an OpenAI server (it sets them at its
  start): an agent that sets them for it fails the check instead of
  having them ignored. `think` becomes `reasoning_effort`, the thinking
  comes back as `reasoning_content`; `format` becomes `response_format`.
- **Telemetry and bench:** what the server reports. `usage` always
  (tokens: enough for the notices on a full context and on lost output),
  times only where a server sends them (llama-server's and Gufo's
  `timings`); no load time and no unloading, so `vaf bench` measures
  such a server warm.
- **Model lists:** `/v1/models` instead of `/api/tags` and `/api/show`;
  no capabilities (tools, vision, thinking) and no family, so what VAF
  decides from them today (keeping earlier thinking, the vision check)
  needs a setting per agent or a default.
- **In the code: a translator behind `orchestrator.client`,** the
  orchestrator and the Ollama path unchanged. The orchestrator calls
  `self.client.chat(**kwargs)` with Ollama's request and reads Ollama's
  stream; the client can be swapped from outside (`job_service` already
  puts `model_requests.RecordingClient` there for "What the model got").
  An `OpenAIChatClient` with the same `chat()` turns the request into one
  for `/v1/chat/completions` and the server's stream back into Ollama's
  chunks (`message.content`, `thinking`, `tool_calls`, `done`). One
  translation, not two: a neutral VAF format would need one from each
  backend and a rebuilt orchestrator; Ollama's format is close to
  OpenAI's (same roles, the same tool schema: the tools need no change,
  at most `ollama_schema` renamed). The price: Ollama's format becomes the
  inner contract. The translator is pure functions, tested with recorded
  streams. Where it is hard:
  1. Tool calls while streaming: OpenAI sends `arguments` as text pieces
     per `index`; the translator joins them and hands on whole calls with
     `arguments` as an object, as Ollama does.
  2. `tool_call_id`: Ollama's history has none, OpenAI needs one; the
     translator gives ids and matches each `role: tool` message to the
     call before it (by order and name).
  3. Options: `temperature`, `top_p`, `seed`, `stop`, `num_predict` (as
     `max_tokens`) carry over; `num_ctx`, `num_gpu` have no counterpart
     (see "Visible, not silent").
  4. `think` → `reasoning_effort` (`true` → `medium`, `low`/`high` as
     they are), the thinking back from `reasoning_content` (the
     orchestrator reads it already); `format` → `response_format:
     json_schema`.
  5. Tokens and times: `usage` with `stream_options.include_usage` gives
     `prompt_eval_count` and `eval_count`; no `load_duration` or prefill
     time: the telemetry shows gaps, never made-up values.
  6. Calls beside the orchestrator: reranking, the flow's decision step,
     `agent_context`, embeddings and the model lists call Ollama
     directly; each takes the same client or stays on Ollama, on purpose.
- **To check before:** tool calls while streaming, a tool call that
  arrives as text, the cache when several agents share one server (Gufo
  kept one session in its default), a context set at the server's start
  shared by every agent on it.

### D5. Chat commands

Commands typed into the chat input that VAF carries out itself, without a
model: no tokens, no wrong guesses, no approval card for something you
started yourself. Their results go into the chat (and, as session notes,
to the model's next turn), so the conversation knows what happened.
Commands are for things where you know exactly what should happen;
anything that needs judgment ("summarize", "answer the mail") stays with
the model or a flow.

**Shared, built with the first command:**

- A command palette: typing `/` lists the commands with a short help;
  names are completed (flows, agents, tasks, skills, triggers).
- A command calls the same API as the UI's buttons: one logic, the same
  validation and rules.
- Results appear in the chat and go to the model as a session note
  (Trico knows that you just rebuilt the index or stored a fact).
- Destructive commands (`/rebuild`, `/forget`) ask first.

**The commands** (suggested order in bold; each a small item of its own):

| Area | Command | What it does |
|---|---|---|
| Flows | **`/flow`** | `/flow` lists the flows; `/flow write_invoice` opens its typed start form in the chat; `/flow write_invoice client=miller amount=120` starts it right away if the values pass. The run appears as a line with a link; its result comes back as a session note when it ends (the mechanism of Trico's `start_flow`) |
| Session | **`/new`** | A new session with the same agent |
| Knowledge | **`/search question`** | The Knowledge search without a model: hits with source chips; to see whether something is found at all before asking the model |
| Knowledge | **`/reindex [folder]`**, **`/rebuild`** | Update the index (new and changed files) or rebuild it completely (asks first); progress as a line in the chat |
| Memory | **`/remember key: value`**, **`/memory`**, `/forget key` | Store a fact, list all facts, forget one (asks first): the memory tools, exactly as typed |
| Tools | **`/tool name args`** | Calls a tool without a model, e.g. `/tool websearch Ollama 0.12`, `/tool get_current_datetime`: to test tools and settings (IMAP, API keys); tools that need approval still show their approval card |
| System | **`/help [question]`** | Lists the commands; with a question it answers from the docs (built-in skill `vaf_help`), the only command that uses a model |
| Session | `/find text` | Searches earlier turns of this session (like `session_history_search`) |
| Session | `/export` | Downloads the chat as Markdown, tool calls on request |
| Session | `/rename name` | Renames the session (to find it in the session manager) |
| Agents | `/agent name` | Switches the agent in the Workbench |
| Tasks | `/task name [key=value …]` | Loads a task as prompt (today a picker), with values starts it at once |
| Skills | `/skill name` | Loads a skill into the conversation for sure instead of hoping the model does (small local models) |
| Agents | `/think off\|medium\|high` | Thinking for the next answer |
| Flows | `/runs` | The latest runs of this session or project, with status and link |
| Triggers | `/triggers [flow]`, `/fire flow trigger` | The triggers with on/off; a test fire like ⚡ in the Flows view |
| System | `/status` | Ollama, models, turns running and queued (job places), triggers on: the dashboard in one line |
| Files | `/files` | Opens the file browser |

**The start form when an agent starts a flow** (with `/flow`, same form):
today Trico asks for each input in the chat and then shows the approval
card for `start_flow` with the inputs as JSON. Instead, the approval card
for `start_flow` becomes the flow's typed start form (the one of the Run
view: one field per declared input, multi-line where the input is text,
required ones marked), filled with what the agent took from the
conversation. You correct or add, then *Start* approves. The agent asks
less (only what it cannot guess), long inputs (a letter, an address) are
typed in a text field instead of the chat line, and what starts is what
you saw. The changed values go back to the agent with the approval, so
its next turn knows what was started.

### D6. Decisions (Ollama System One) — first version ✅

Ollama's `/v1/systemone` (server v0.35+, `ollama` Python package 0.6.3+,
a System One model such as `nimble`) answers questions about a state with
probabilities instead of generated text: `choice` (one of 2-26 options),
`noul` (probability of true), `score` (a place on a scale). Flows are where
this pays off: a chat UI shows an answer, a flow can route on it and on how
sure it is.

1. ✅ Step type `decision` (`state`, `questions` with `choice` / `yes_no` /
   `score`, `model`; `VAF_DECISION_MODEL`), result per question with
   probabilities, conditions route on `.choice` / `.yes` / `.confidence`;
   flow check, editor card with a questions editor, references for the
   steps after it.
2. ✅ Tested against the real endpoint with `nimble` (2026-10-03): the
   answer format matched; `probability` for choice, score probabilities
   by level and a `confidence` for yes_no (System One's measure: 1 minus
   the normalised entropy) were added from what the real answers showed.
3. ✅ `vaf setup` reports a server older than v0.35 and the decision model
   (optional, `--with-decisions`); the first start and the UI do not ask
   for it.
4. ✅ (experiment) The knowledge reranker with System One: `rerank_decision`,
   one yes/no question per candidate, sorted by the probability of yes;
   a choice in the Knowledge search, `vaf knowledge eval --rerank-decision`
   next to `--rerank`. Measured (2026-10-03): slower than the chat model's
   rerank, the same top hit; not worth it with `nimble` for now.
5. Answer evaluation for `vaf knowledge eval --answers` (`yes_no`: does
   the answer match the expected one?).
6. Natural-language conditions for watch triggers (`when:` as a
   `yes_no` question on the tool's result).
7. ✅ Template: the example flow *Triage a message* (decision → route
   when sure, review when not) and *Compare decision and agent* (the same
   message by both kinds of step, side by side); a mail-trigger variant
   later.

### D7. Skill packages and a skill library (idea, decide after the release tests)

Why: what an agent carries costs time in every new chat. Measured
2026-10-05 (gemma4:12b MTP, Ryzen AI Max 385): "Why is the sky blue?" took
22 s with an empty agent and 39 s with `vaf_default` (5,655 tokens of
prompt, skills and 28 tools prefilled, generation 12 % slower); a
one-tool agent called its tool and answered in 5 s. Delegating to a
sub-agent keeps tools out of the caller's context, and `vaf_slim` with
the `delegate_*` skills showed that gemma4:12b delegates reliably.

Not tools that change during a turn: the chat template puts the tools at
the start of the prompt, so changing them throws Ollama's cache away, and
the history would hold calls of tools the next turn no longer has.

1. **Skill packages:** a skill folder may bring its own sub-agent
   (`agent.md`: model, tools, `num_ctx`, prompt) next to `SKILL.md` and
   `references/`. `run_sub_agent(agent="<skill>")` runs it, in the
   caller's sub-session as now, allowed only for the caller's skills. The
   caller needs `run_sub_agent` and one line of description per skill;
   loading the skill first is only needed when the description is not
   enough to decide. The skill inspector shows the agent with the agent
   form. First case: weather (`geocode_search`, `generic_api_request` and
   the Open-Meteo instructions), which takes the two most expensive tools
   out of `vaf_default`; measured before/after with the inspector and
   `vaf bench`.
   - Compatibility rule: `SKILL.md` stays complete on its own (an agent
     with the tools can follow it without the sub-agent); engines that do
     not know `agent.md` ignore it, as they ignore what they do not use
     in `references/`. Tool names are VAF's anyway.
   - Skills naming agents in `agents/` (the `delegate_*` skills) stay:
     `email_manager` is also used directly in the Workbench.
2. **Skill library for all projects:** `~/VisualAgentForge/skills/` as a
   level between the project's skills and the built-in ones (lookup:
   project → library → built-in, the pattern built-in agents and skills
   already follow). The library can be a git repository: sharing is
   cloning, no marketplace, no server.
   - A package brings prompts and tool rights: importing someone else's
     is like running their code. Importing stays a deliberate step
     (copy or clone, visible in the skill inspector as *library*), and
     approvals apply as for every tool.

### D8. From a chat to a flow ("Record & Forge")

Why: a flow is the durable form of work, but writing steps, templates and
reviews is a hurdle for people who are not developers. The work itself
often happens first in a chat: the user does it once with Trico or an
agent, sees that it works, and wants it again. The chat already holds what
a flow needs: the tool calls with their arguments (`tool_calls` log), the
order (rounds in the history), the approvals, the delegations
(sub-sessions). A chat is not a clean recording though: it has detours,
errors and corrections, so the result is a **checked first draft** the
user reviews, never a flow that is saved or run by itself.

1. ✅ **The skill `flow_authoring`** for `vaf_builder` (2026-10-09):
   design rules, step types, templates, reviews, triggers, the output
   format, and how to turn chat work into a flow. **→ Flow editor** under
   an answer opens the flow in *Flows › Edit*, unsaved; an answer with a
   flow and its task offers both. Already works from a chat: switch the
   session's agent to `vaf_builder` and ask for the flow.
2. **Session trace:** a module `session_trace.py` (module functions) that
   turns a session into a compact list of steps: tool calls with
   arguments and a shortened result (keys and columns, not the full data),
   the user's messages, approvals, delegations with their sub-session.
   Found without a model:
   - **Data flow:** an argument that appears literally in an earlier
     tool result becomes a reference `{{ steps.<id>... }}`.
   - **Input candidates:** values the user typed (a file, a name, an
     amount) that later appear in arguments.
   - **Review candidates:** where the user corrected or confirmed
     something, and every approval.
   Schema in `schemas/`, endpoint `GET /sessions/{id}/trace`; tests with
   recorded sessions.
3. **Draft:** a skeleton without a model (tool calls → `tool` steps,
   delegations → `agent` steps with that agent, approvals →
   `approve: true` after a review step), then `vaf_builder` fills in
   names, prompts and the tasks the agent steps need, from the trace and
   the skill. The consistency check runs on the result; its problems go
   back to the model once. The trace the model got stays visible (what
   went to the model is never hidden).
4. **UI: "Turn into a flow"** in the chat. A dialog lists the found
   steps: keep or drop each, a value fixed or a flow input, "review
   before this step?", and at the end "when should it run?" (none, a
   schedule, a folder, a mail folder). The draft opens in *Flows › Edit*,
   unsaved, as in step 1.
5. Docs (flows page, test plan with real sessions and models).

Open questions:
- Long sessions: the trace must fit the builder's context; results are
  shortened to their shape.
- Not every tool call is a fixed step: a call whose arguments came from
  the model's judgment ("which of these mails are invoices?") belongs in
  an agent or decision step. The heuristic marks such calls; the dialog
  lets the user decide.
- A tool that lists the project's agents and tasks would let the builder
  reuse them instead of writing new tasks (also useful in step 1).

### D8b. *Build a flow*: from contracts to intent (review 2026-12-06, after the release)

A review of the build system after two weeks of `vaf bench-build`. What
holds: checks in layers (static check, unambiguous repairs, a trial on
the example data, a design review, the person deciding), the builder a
flow itself, messages written for the model, a bench that reproduces.
What does not hold yet, with what to do:

1. ✅ **Items per step in the result** (2026-12-06): the trial's line ends
   with what each step gave ("filter sources 0"); two built *sources*
   flows that rated nothing had shown as "0 errors, 1 hint".
2. **Expectations with the examples:** the builder (or the person) writes
   what the example inputs should give ("3 sources rated", "Anna gets 2
   tasks, the one said twice only once"); the trial compares. The check
   then tests the request, not only the contracts: every bad flow of the
   bench runs (a filter dropping all, duplicates by text, a part size that
   sidesteps "in parts") passed the contracts.
3. **Agents for real in the trial** (an option, one or two items with the
   real model): today agent steps give samples of their schema, so the
   scripts after them never meet real data; *minutes*' merging of
   duplicates got placeholder tasks and its weakness never showed.
4. **Rounds of form apart from rounds of content:** most qwen4 builds
   spent a round on form (a Python block left out, fences, `output` on a
   nested step, an unused task input), and one build was lost to it. Either
   such rounds do not count, or the answer gets a format with less room for
   it than nested Markdown blocks.
5. **Concerns of the design review into a round, on a click:** the person
   picks the concerns that are right; a correction round gets them.
6. **A broader bench:** a control request nobody tunes for, several runs
   per model, and the result checked by running the built flow (e.g.
   *minutes* on the transcript with a real model, counting the merged
   tasks), not only by reading it.

### D9. Git: flows around code (idea, after the release)

Why: coding agents that work in git exist (Aider, also with Ollama; Claude
Code, Cline, OpenHands), and local models are weak at changes across many
files (the builder benchmarks). What VAF adds are recurring jobs *around*
code in small pieces with a person's review: a review per changed file (a
file's diff fits 32k), docs checked against rules (like this repository's
CLAUDE.md), release notes from the log, small repeated changes over many
files. VAF works on its own copy, never in the user's checkout or origin,
and the user reviews with git and diff.

Stage 1, read only:
- A flow can call `git` and `ruff` already today (a script with
  `execution_mode: cli`), so *Review a branch* can start with cli scripts.
  Own git tools add what scripts lack: git with hooks and fsmonitor
  disabled, only the repositories the project names, and use by chat
  agents too.
- Condition for own tools (2026-11-13): they work **without an installed
  git**, from Python, so they help where git is a hurdle (Windows). The
  cli scripts above need git; the tools must not. Candidates, to decide
  with a short spike (status, log, diff of a branch, a local clone or
  worktree, a commit, on Windows too):
  - `pygit2` (libgit2 bundled in its wheels for Windows, macOS and Linux;
    libgit2 runs no hooks and knows no fsmonitor, which removes most of
    the safety work below; GPLv2 with a linking exception);
  - `dulwich` (pure Python, no native part; slower on big repositories;
    check that its commit runs no hooks and whether it does worktrees, else
    a local clone into the session's work folder; Apache-2.0 or GPL).
  `GitPython` is out: it calls the git program.
- Tools `git_status`, `git_log`, `git_diff` (a branch or range),
  `git_show`, `git_files` on repositories the project names
  (`GIT_REPOS=name:path` in the project's `.env`; tools reach nothing
  else, like `path_resolver` today).
- A flow *Review a branch*: the changed files, one `code_review_agent`
  call per file's diff, findings collected, a review step, a report (later
  PR comments). The `code_review_agent` gets real material instead of
  pasted snippets.
- A static check before the model, as the old dev template
  `code_analysis_flow` did (removed 2026-09-24, old format, read any path):
  `ruff` (or the repository's linter) as a script step over the changed
  files in the run's work folder, its findings given to the review agent
  with the diff.
- Measures whether local models find useful things per file; that decides
  stage 2.

Stage 2, changes in a copy:
- Per run a `git worktree` on a branch `vaf/<run>` in the session's work
  folder; edits with `apply_text_edits`, `git_commit` only on that branch;
  no push (or only to `vaf/…`, with approval). A review step shows the diff
  before the commit; the user reviews `git diff main..vaf/<run>` and
  merges.
- GitHub or other hosts only optionally, later: PR comments through
  `generic_api_request` with a token (keys reach only their listed hosts).
  Plain git first, so Gitea, GitLab and no server at all work too.

Safety:
- git runs code from a repository (hooks, `core.fsmonitor`,
  `core.sshCommand`, filter drivers): the tools call git with a fixed
  argument list, no shell, and those disabled
  (`-c core.hooksPath=/dev/null` …).
- Code is outside content (a comment can carry instructions): the git
  tools are `external_content=True`; commit and push ask for approval.

### D10. Ideas from Hermes Agent (idea 2026-12-05, after the release)

Hermes Agent (Nous Research) stands out with a learning loop, a reviewed
memory and a gateway to messengers (most of it as the project describes
itself). Three ideas for VAF, each visible and confirmed by the person,
never in the background (no hidden prompts):

1. **A memory review, proposed:** after a longer session (or on
   request) Trico proposes what he would keep (facts about the person,
   decisions, preferences) as a list; the person ticks what goes into
   memory (`memory_store_fact`). Hermes reviews every 10 turns on its own
   and saves; here nothing is stored unseen.
2. **Skills from experience, reviewed:** when a chat solved something
   hard in several steps, the agent proposes a skill (the steps as
   instructions), shown in the skill inspector before it is saved and
   loaded. Close to D8 (a chat becomes a flow): a skill is the smaller
   step, for work that stays a conversation. Hermes writes and loads its
   skills itself; a skill that writes itself unreviewed is an opening for
   whatever a web page or a mail slipped into the chat.
3. **Trico on a messenger:** Signal, Matrix or Telegram as a channel next
   to mail (a mail trigger with `session: trico` exists). First with what
   VAF has: a webhook trigger for incoming messages and a tool step or an
   `http_utils` call for the answer; a gateway of its own only if that
   carries. Sender checks as for mail (only known senders, the review
   rules unchanged).

### D11. Drawings as SVG: a tool `render_svg` (idea 2026-12-13, after the release)

Tried with an agent `line_artist` and a skill of its own (not part of
VAF): a line drawing of an animal, a house or a car, rendered to PNG and
looked at by `vaf_image_analyzer`. What came out:

- **Models draw in SVG, not in drawing commands of our own.** With Typst
  helpers (`circ`, `oval`, `lines`) every animal was stacked circles; with
  SVG paths written by the model a mouse and a giraffe got a real outline.
  SVG is what the models saw in training.
- **The plan decides, not the look:** a closed silhouette through
  landmarks all the way around, proportions in one unit taken from the
  real subject (a giraffe's legs as long as its neck), four legs in two
  pairs, a worked example of a four-legged animal. Without that skill a
  large cloud model drew stacked shapes too.
- **The look by a vision model catches little:** missing or tiny parts,
  yes; proportions and structure barely (gemma4:26b passed a body without
  a back line, and reported ossicones and legs it could see as missing).
  Compared with a photo it was useful.
- **What to expect:** a pictogram or a children's book drawing, not a
  line art like an image model makes. A leading chat model asked for a
  line drawing gives an image model's picture; asked for SVG, a cartoon
  of the same kind as ours.

Today SVG goes through `render_typst`: the SVG in a raw block of a Typst
frame. That works with no new dependency, but the model writes the frame
every time, the kept source is a `.typ`, an SVG output is Typst's
re-encoding without the model's comments, and `write_text_file` takes no
`.svg`. A tool `render_svg`: SVG text in, PNG (or the SVG as it is) out,
the `.svg` kept beside it and changed with `edit_text_file`, like the
`.typ` of `render_typst`; inside it Typst again (resvg), so no new
dependency (cairosvg would need Cairo, hard on Windows). It checks what
breaks a file silently: the namespace (`xmlns="http://w3.org"` is not
SVG; Typst reports "missing root node", a browser shows XML), a missing
`viewBox`. A drawing skill with the plan above could ship as an example
pack then.

**The drawer looks at its own drawing** (idea 2026-12-21). Today a chat
model never sees pixels: an image it renders or the user attaches stays a
file in the work folder, the model gets its name, also in the next round.
Only `run_sub_agent` hands images on, to `vaf_image_analyzer`, which then
describes in words what the drawer has to map back onto its code (and
sees neither the request nor the plan). A model that can see (gemma4)
should look itself: render, look, improve, in one job.

- Not a tool of its own: `render_typst` (and `render_svg` later) gets an
  argument like `look: true`; with a PNG output the image goes along with
  the tool's result to the next model call. Other tools may use the same
  way later (a chart from a table, a PDF page); an uploaded photo stays
  with `vaf_image_analyzer`.
- A model without `vision` in Ollama's capabilities (mistral-5-nano) gets
  no image but a plain answer: it does not see images, ask
  `vaf_image_analyzer`.
- Only the newest image goes along (one costs several hundred to over a
  thousand tokens); in a later round the history names the file.

Much of it exists for the sub-agent:

| Part | There | Where |
|---|---|---|
| Finding and checking image paths (file rules, an error listing the session's images, at most `MAX_IMAGES`) | ✅ | `run_sub_agent.py`: `resolve_images`, `available_images` |
| An image on a message to Ollama | ✅, on a job's first message only | `job_service.py` |
| Images through the history | ✅ for plain messages | `history_to_ollama_messages.py` |
| A test that the image reaches Ollama | ✅ | `tests/test_orchestrator_images.py` |
| An image after a tool, inside a round | ❌ | the ReAct orchestrator (with tests) |
| Whether the model sees images | ❌ | the capabilities `vaf bench` already reads |
| Leaving older images out | ❌ | the history |

Open: how often this matters beyond drawings (a chart checked before it
goes into a report, a page rendered and read back) is not known yet.

### D12. `vaf bench-vision`: vision models measured (idea 2026-12-21, after the release)

`vaf bench` measures agents, `bench-build` builders, `bench-flow` a flow;
what an image model reads right is not measured. Built like the meeting
bench: fixed test images, a key, a script that scores (no model judges).
The images are made with Typst, so the truth is known, with no licence
question and no private data:

| Task | Test image | Tests | Key |
|---|---|---|---|
| A receipt | items, total, date; slightly turned, some noise | reading text | total, date, number of items |
| A letter | a scanned-looking letter | finding fields | sender, date, amount, deadline |
| A chart | bars with known values | numbers from a picture | the largest bar, a value within 5 % |
| A table | a screenshot of a table | rows and columns | three cells |
| Counting, places | shapes in colours | precision, not impression | how many red circles, what is left of what |
| Not there | a receipt without VAT, asked for the VAT | saying "not visible" | no invented value |
| A drawing | line drawings with known faults (a short neck, three legs) | proportions, the giraffe question | the fault named |

Run through `vaf_image_analyzer`, as VAF uses images; per model: right per
key and trap, seconds, the tokens an image costs (Ollama reports them in
the prefill), memory. Candidates: gemma4:12b and 26b, muse-glimmer-1.5
(`think` defaults to `xhigh`: set `low`), molmoweb2, qwen4. The result
decides `VAF_DEFAULT_VISION_MODEL`, which today simply follows the
default model.

### D13. Ideas from SparkACEHarness (ideas 2026-12-28, after the release; nothing decided)

Read in the README and the whitepaper of SparkACEHarness, a harness for
1.7B/4B models (Apache-2.0); their code not looked at, their numbers not
checked (one run per task, mostly their own benchmarks). Only ideas to
look at after 2.0, each to be measured on VAF's own run records first:

1. **A task-state line of facts only:** the harness, not the model,
   tells what was done, e.g. "pg84.epub: read 0–290,875 of 438,820
   characters" built from the `read_file` calls. Seen 2026-12-27: a 32k
   chat read 66 % of a book, older results were shortened, and its
   summary covered a quarter without saying so. Facts, not instructions:
   theirs were followed in 109 of 405 traces.
2. **A repetition guard on the stream and a cap on thinking:** a tail
   that repeats ends the request (they check every 200 characters).
   Seen in the code bench: devstral in a loop, qwen4 `low` with 29,607
   tokens out until the context was full. Ending the thinking and going
   on would need a prefilled answer; whether Ollama allows that with its
   thinking parser is open.
3. **Failed tool arguments folded** to one line, so a model does not
   repeat them (they report 76 % fewer repeated failures).
4. **A built flow accepted on held-out data** (D8b): run it on new input
   with other sizes than the example it was built from, with a verdict
   (ship, try more, back to the builder).
5. **Checks on delivered files** as a list for check steps and maybe the
   chat: empty or header-only tables, placeholders left, duplicate
   sections, totals that do not add up.

### E. Code review and tests

Modules were built as needs came up, so conventions differ between areas.
Review one area at a time; each review ships tests and a docs page.

Status per area:

| Area | Status |
|---|---|
| Tools, `path_resolver`, tool executor | ✅ reviewed (see B) |
| Config (`config.py`, project `.env`) | ✅ reviewed (one place, tested) |
| Knowledge / RAG | ✅ reviewed (2026-09-24, see below) |
| Sessions, turn history, DB services | partly: history reworked (incremental, `tool_calls`); `db_services.py` not reviewed |
| Flows (executor, resolver, check) | built with tests in M1–M4; no separate review |
| Agent / task / skill loaders | ✅ reviewed (2026-09-24, see below) |
| Project handling (`project_loader`, templates) | ✅ reviewed (2026-09-24, see below) |
| Job service and worker, job broadcaster, jobs API | ✅ reviewed (2026-09-24, see below) |
| Memory service | ✅ reviewed (2026-09-24, see below) |
| API layer and frontend API clients | ✅ reviewed (2026-09-24, see below) |
| Chat UI | ✅ reviewed (2026-09-24, see below) |
| Launcher | ✅ reviewed (2026-09-24, see below) |

Job service review (2026-09-24):

- The worker is a class per job (`AgentJobRun`) instead of a 300-line
  closure with `nonlocal` state; `run_agent_worker()` and cancellation
  (cooperative, checked between orchestrator steps) are unchanged.
- Job statuses in one place (`schemas/jobs.py`): `started`, `completed`,
  `error`, `cancelled`; the unused `running/executing/pending` are gone.
- The jobs API returns schemas (`JobInfo`, `JobListResponse`, …) instead of
  hand-built dicts. `JobExecutionFactory` became module functions.
- A failed chat job is logged once (it was raised again into the server,
  which logged the same traceback a second time).
- Known, left as is: a sub-agent runs in its own event loop and is not
  stopped with its parent (it ends, then the parent stops); stopping a
  flow step's job stops the flow run (its task is the run's task).

Loader review (2026-09-24):

- `AgentLoader`, `TaskLoader`, `SkillLoader` (only static/class methods)
  became modules of functions (`agent_loader.load_from_file(...)`); the
  loaders also own "id → file" (`agent_file`, `task_file`, moved from the
  job factory), so the lists and what a job can run agree: only files
  directly in `agents/` and `tasks/`.
- One frontmatter parser (`core/frontmatter.py`) for all three; the agent
  and task loaders split at the first `---` anywhere and accepted a
  frontmatter that is no mapping.
- Removed: the `---user---` split (its template was never used and cut
  the system prompt), unused list functions, `print` warnings (now the log).
- Fixed: `GET /agents/<id>` always failed (`project.get` does not exist)
  and did not keep the id inside `agents/`.

Project handling review (2026-09-24):

- `projects.json` is read in one place (`registered_projects()`, used by
  the API, the CLI and the startup clean-up; it was parsed three times)
  and written atomically. Before, an unreadable file was treated as empty
  when a project was created, which dropped every other project.
- Creating a project removes its folder again if a step fails (the name
  stayed blocked by "already exists"); the database is created on first
  use like for every project (with its virtual tables), not by a second
  engine at creation.
- `dev_templates/` (unused, one agent without frontmatter) removed;
  German docstrings in `schemas/project.py` translated; first tests for
  project creation (`tests/test_projects.py`).
- Seen on the way (frontend): after switching the project the agent
  inspector still notified on the old page ("Client has been deleted"
  warning); ✅ fixed in the chat UI review.

Memory service review (2026-09-24):

- `MemoryService(db)` (a class holding only the DB session) became
  functions taking `db`, like `db_services`; `SHARED` lives with the model.
- Fixed: a sub-agent (`<session>/sub_<id>`) had a memory of its own and
  could not read the facts its caller shared; it now uses the caller's
  session, the same rule as for files (`file_session_id`).
- Known, left as is: an agent named `shared` cannot store private facts
  (its name is the owner of shared ones).

API and client review (2026-09-24):

- Files API: paths were only kept inside the project folder, so
  `GET /files/agents/..%2F.env` returned the project's secrets and the
  workbench type could write `.env`; now inside the file type's folder.
  Workbench files of a session use `path_resolver.session_dir` (a
  sub-agent's session was cut to its last part).
- `POST /flows/executions/{id}/pause` needed no key; flow runs of another
  project could be read, paused and cancelled, and tool approvals of every
  project were listed and could be decided with any key. A test now
  checks that every endpoint but "create project" needs a key.
- Hand-built dicts replaced by schemas (approval decision, knowledge
  folders); the session contract moved to `schemas/sessions.py`, so the
  client validates it instead of guessing field names.
- One `error_text()` for the clients' error messages (six variants).
- Removed: `GET /sessions/{id}/jobs` (duplicate of `GET /jobs?session_id=`),
  `GET /skills/{name}`, unused client methods, a probing `hasattr` chain
  in the tool schema endpoint; German comments translated.

Launcher and knowledge review (2026-09-24):

- Launcher: `--reload` watched the working directory (from the home
  folder: every project's scripts), now only the package; the port comes
  from `VAF_API_URL`; a failing server exits with its code, no traceback.
  `--host ::` stays.
- Chunker: nested lists duplicated their later items, HTML blocks and
  block quotes were dropped, a heading with brackets or '=' counted as
  code; large tables repeat their header row per piece; a heading is no
  chunk of its own. No tokenizer any more (a Hugging Face download that
  failed every file offline): sizes are estimated from the length, the
  model's real counts (`prompt_eval_count`) are logged as an average per
  indexing run.
- Embeddings: one request per batch of 32 chunks instead of per chunk,
  computed before the old chunks are replaced (`embeddings.py`, shared by
  indexing and search).
- `KnowledgeService` (a class holding only the DB session) became module
  functions; indexing uses `KnowledgeIngestor` (one object per run: its
  tokenizer is loaded once).

Chat UI review (2026-09-24):

- The chat's live view of a running job was a copy of `LiveStepsView`
  (the flow run view's); it uses `LiveStepsView` now, with the answer as a
  "Final answer" card (`answer_title`). `stream_renderer.py` (unused) and
  the `thinking_live` special cases are gone: `render_message_step`
  (moved to `components/`, shared by chat and flows) knows the type.
- Views switch the chat's session with `ChatUI.switch_session()` instead
  of calling a private handler.
- The agent inspector no longer notifies (or renders) on a page that a
  project switch has already replaced.

Checklist per area:

- Shared contracts in `schemas/`, no hand-built dicts on the wire.
- English comments and docstrings (e.g. `launcher.py` is still German).
- Errors are visible (no silent fallbacks, no `hasattr` probing).
- Tests without Ollama; UI logic tested without a browser where possible,
  plus a few browser smoke tests for the main views.

✅ Small known item: the example flow's script tag `#pdate` (now `#hello`).

#### After the release: code quality (assessment of 2026-11-25)

Static analysis (ruff, mypy, bandit) and the security review of 2026-11-25
found no real errors left in the core, but four structural weak spots,
in this order:

1. **Broad exception handlers.** About 120 `except Exception` in `src/`.
   Many are deliberate (a broken trigger must not stop the server, a tool
   error becomes a result the model reads); some may swallow errors that
   should be seen. Go through them: keep the deliberate ones with a comment
   why, narrow the others to the exceptions meant, log what is caught.
   First, because it helps most when VAF runs on other people's computers.
2. **Split `trigger_service.py`** (about 1,240 lines, one class for all five
   trigger kinds) into one part per kind (schedule, folder, mail, webhook,
   watch) behind the shared start, claim and event logic. The kind modules
   (`trigger_mail`, `trigger_webhook`, …) are there already.
3. **Types beyond the core.**
   - The SQLAlchemy models move to `Mapped[...]`: mypy then sees `job.status`
     as `str` instead of `Column[str]` (about 50 findings).
   - Tools become a typed object instead of a function with attributes
     hung on it by `@ollama_tool` (`ollama_schema`, `args_model`, …).
   - `FlowTrigger.id` is a `str` after validation (about 60 findings in
     `trigger_service`), and the `Optional`s that are never `None` at run
     time (`self.db` in the job worker) are resolved.
   - Then mypy in CI ([tool.mypy] `files`) grows area by area: services,
     tools, frontend.
4. ✅ **Split `flow_check_service.py`** (1,670 lines, 2026-11-27): pure moves
   by subject, behaviour unchanged (all tests unchanged but their imports):
   - `flow_draft.py` (~525): what *Build a flow* does with an answer:
     `check_text`, `draft_parts`, `repair_draft`, `repair_field_refs`,
     `tool_notes`, `outline`;
   - `flow_versions.py` (~105): saving a built flow: `replaced_files`,
     `users_of`, `next_version`, `own_flow_ids`;
   - `trigger_check.py` (~210): the triggers' part, functions on the flow
     instead of methods of the checker;
   - `script_escapes.py`: doubled backslashes in scripts;
   - `flow_check_service.py` (~915): the check of a flow's steps and
     references.
   Still to do when the core is next changed: the tool-argument checks
   (`_check_tool`, `_text_for_list` and their helpers, ~150 lines) into a
   module of their own; they read the scope of the steps seen so far.
5. **The other large modules** (no module over about 800 lines, see
   CLAUDE.md), split by subject when a change touches them:
   `frontend/.../flow_ui.py` (1,433), `trigger_service.py` (1,239, item 2),
   `flow_editor.py` (1,012 after its form cards moved to `flow_editor_forms.py`,
   2026-12-30), `chat_ui_class.py` (1,110). ✅ `cli.py`
   (1,105): the bench and knowledge commands in `cli_bench.py` and
   `cli_knowledge.py` (2026-12-06). ✅ `schemas/flows.py` (965): the form
   fields and their values in `schemas/forms.py` (2026-12-30, 807 left).
6. **Two tests that fail now and then on CI** (2026-12-11), in code that
   runs in background threads and tasks; neither reproduced locally
   (30 single runs, 15 of its module, 12 under CPU load), and a stress
   test of writing and taking a session note at once lost no note:
   - `tests/test_flow_tools.py::test_review_note_is_replaced_by_the_newer_one`
     (the note a flow started from the chat leaves its session; once on
     Ubuntu, Python 3.12, passed on the re-run);
   - `tests/test_turn_history.py::test_cancelled_turn_keeps_the_tool_calls_it_made`
     (twice on Windows, 2026-12-10 and 12-11).
   Find the cause, with more logging in CI if needed (what was written,
   taken and when); never loosen or skip them.

Not urgent: the remaining classes of only static methods
(`SystemPromptBuilder`, `FlowLoaderService`), `List`/`Dict` next to
`list`/`dict`, and the two most nested functions (the ReAct turn loop,
the page setup in `frontend/main.py`).

### F. Audit trail (designed, postponed)

Goal: for every output, show exactly what produced it.

- Per job / flow run: git `HEAD`, dirty flag and a content hash of every
  agent, task, flow and skill file used.
- RAG provenance: chunk ids, source file and file hash per retrieval.
- HITL decisions and edits (who, when, what changed) as part of the run.
- An exportable run report.
- ✅ First piece: turns saved step by step (cancelled and failed turns keep
  their tool calls) and the append-only `tool_calls` log (`vaf tool-calls`).

### G. Docs and examples

Started. Structure and page template are in
[`flows_roadmap.md` §5](flows_roadmap.md#5-documentation-workstream):
user perspective first, developer perspective last. Examples should run
end-to-end on a typical laptop model (e.g. proposal from a tender, weekly
client report, research brief, mail triage).

A tutorial in the getting started guide that leads through building
*Synthesize documents* with *Build a flow* (request, check and trial, the
run record, a change request, a step by hand), next to or instead of some
example flows: a user gets the example and learns how to get there. Its
material: [builder_journey.md](builder_journey.md).

Small examples from real use go into the concept pages first, for the
tutorial to take up: an agent fitted to a skill in the Skills view
([skills](../concepts/skills.md#example-an-agent-fitted-to-a-skill),
2026-11-22).

A second chapter, **extending a flow** (idea, 2026-11-15): *Collect
sources* gets papers from OpenAlex as a second source next to the web
search, with *Build a flow* beside the flow (*Edit › Builder*, so it
changes the flow instead of writing a new one). The request: an optional
input `paper_query` (an English phrase in quotes) and `year_from`; only
when it is set, a tool step `openalex_search`; its hits join the web
search's candidates before the pages are read (`pdf_url`, else `url`;
duplicates once; where each came from); reading, rating, review and adding
unchanged (`scrape_website` reads PDFs); a column *Source* (web, paper) in
the review. Example inputs with a `paper_query`, so the trial calls
OpenAlex for real. What the chapter shows: how a new tool reaches the
builder through its `data_note` (the typical mistake: a script that reads
OpenAlex's results with the web search's field names), a second trial
without `paper_query` (the flow runs as before), and the *Source* column as
the measure of the gain. Its material: the run record of a real build
(2026-11-15: `qwen3.8:27b` built it right at the first draft, 13.5
minutes; the condition's result read as `openalex_search`'s data, the
origin carried through to the review table; the trial called OpenAlex for
real).

A third chapter, **rebuilding a bottleneck** (idea, 2026-11-15):
*Synthesize documents* writes its dossier in one call from all summaries;
with 22 to 31 sources even `gemma4:26b` left six out without a reason.
The request to *Build a flow* beside the flow: everything up to the
summaries stays; a step `themes` (an agent without tools, given only the
file names and each summary's "In short") answers
`{themes: [{title, sources}]}`, 3 to 6 themes, every source in one, at most
8 per theme; a script checks it (unknown names dropped, sources without a
theme into "Further aspects"); a loop writes one section per theme from
that theme's summaries only, with its unused sources and why; a last call
writes title, introduction, contradictions and open questions from the
sections; a script joins the dossier in the format `check_dossier` reads
(the sources not used last). Example inputs: a folder from *Collect
sources* and the question. What the chapter shows: a model ordering a
short list where it cannot hold a long one, code checking what a model
does not do reliably, the cost (5 to 8 calls more against about 80 for the
summaries), and measuring the gain with the check's counts before and
after.

Shorter pages before the release: *Recent changes* keeps the last weeks,
older days move to a changelog page; the triggers get a page of their own
next to flows. Agents read long pages by section already (2026-11-01), so
this is for people reading them.

✅ Before the release (decided 2026-11-01): few examples, in English. The
pack *text* is English (2026-11-18: `proofread_text` and the agent
`proofreader`, before `text_korrigieren` and `lektor`), and so are the pack
titles and descriptions in `templates/examples.yaml` (the pack names stay).

✅ The *Arbeitszeugnis* pack is not in the release (decided 2026-11-10:
German only, an interest of its own): since 2026-11-18 it is hidden
(`hidden: true` in `examples.yaml`: not in the new-project dialog or
`vaf examples list`, still added and updated by name). Its files stay in
the template until packs can be installed from outside.

Example packs installable from outside VAF (decided 2026-11-10, after the
release): VAF keeps two or three basic examples; other packs live in
repositories of their own and are added with e.g. `vaf examples add <folder
or git URL>` (the pack format, `examples.yaml` and its folders, nearly
allows it already). Examples then do not tie the code, its tests and its
documentation to them.

Launch polish: a version number that is shown (✅ `v0.1.0` in the footer
and the API) and released (a git tag and a GitHub release: open), ✅ CI
running the tests and ruff/mypy, ✅ screenshots in the README, ✅
`docs/developer/writing-tools.md` (B, 2026-11-24).
When the repository goes public: switch on *Settings › Code security ›
Private vulnerability reporting* (GitHub offers it for public repositories
only); `SECURITY.md` points to it.

---

## 4. Suggested order

**First after the release: D4c**, the OpenAI API as a second backend
through a translator behind the orchestrator's client (decided 2026-12-30).
The hardest problems of December came from Ollama, not from VAF: its qwen4
parser cut answers at a `<tool_call>` token, tool results needed
`tool_name`, it placed layers by 0.5 GB of VRAM until `num_gpu 99`, and it
unloads two models by an estimate far above what they take. Gufo read the
same agent turn about three times as fast. llama-server, LM Studio, vLLM
and Gufo all run locally, so it stays local-first; the orchestrator stays
as it is. Then A.7 (16b), small and promised.

| # | What | Why now |
|---|---|---|
| 1 | ✅ B Tool review (path safety, robustness, tests) | Security; small, clear scope |
| 2 | ✅ Conditions + HITL, ✅ declared flow inputs | Unblocks real flows and the CLI's `--input` |
| 3 | ✅ C CLI (`flow run/check`, `knowledge reindex`) | Scheduled runs without a scheduler |
| 4 | ✅ A/M3 tool approval gate | Needed before unattended runs send mails or call APIs |
| 5 | ✅ D.1 Dashboard | Overview of CLI/cron runs and waiting HITL steps |
| 6 | ✅ D.2 Knowledge UI | Makes the RAG system visible and tunable |
| 7 | ✅ D2 Turn limits | Felt daily with local models |
| 8 | ✅ A/M2 sub-flow, loop `on_error` | Real flows need them |
| 9 | F Audit trail | Builds on runs, HITL and RAG provenance |
| 10 | A/M5 Dynamic sub-flows | After HITL, so generated flows can be reviewed |
| 11 | Flow triggers ([plan](triggers_roadmap.md)), phases 0–6 ✅ | Flows that start themselves: schedule, folder, mail |
| 12 | D4 Several Ollama servers | Unattended and parallel flows pay off with more than one model server |
| 13 | D5 Chat commands, `/flow` first | Known flows from the chat without a model turn |
| 14 | D6 Decisions, ✅ step type; real-endpoint test, setup check, reranker next | Routing with probabilities: what a flow can do and a chat cannot |
| 15 | D7 Skill packages and library (decide after the release tests) | Capable agents that stay small; modules shared between projects |
| 16 | D8 From a chat to a flow: ✅ skill `flow_authoring`; trace, draft, dialog next | Work done once in a chat becomes a reviewed, repeatable flow |
| 16a | D8b *Build a flow* from contracts to intent: ✅ items per step; expectations with the examples, real agents in the trial, form rounds apart, review concerns on a click, a broader bench | Built flows that do what was asked, not only what the contracts say |
| 17 | D9 Git: read-only tools and *Review a branch* first, changes in a worktree later | Recurring work around code with local models, reviewed with git and diff |
| 16b | A.7 A loop gets one sub-session (after D4c) | `session_history` in loops does what one expects; files and sessions apart |
| 17a | D10 Ideas from Hermes Agent: a proposed memory review, reviewed skills from experience, Trico on a messenger (after the release) | Agents that remember and learn in the open |
| 18 | E Code quality after the release: exception handlers, split `trigger_service`, types, split `flow_check_service` ✅ and the other large modules | Errors visible on other computers; the largest modules easier to change |

Running alongside: E (review + tests, one area at a time), G (docs and
examples), D.3/D.4 (small UI items when they fit).
