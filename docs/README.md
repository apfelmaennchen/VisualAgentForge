# Visual Agent Forge documentation

Start with the [project README](../README.md) for what VAF is and the
quickstart. The pages here go into detail, from the user's view to the
developer's.

## Pages

| Page | Status |
|---|---|
| [Getting started](getting-started.md): install, first project, chat and flow, dashboard, models, troubleshooting | written |
| **Concepts** | |
| [Flows](concepts/flows.md): steps, templates, declared inputs, review steps, runs | written |
| [Tools](concepts/tools.md): the tools, approvals, safety rules, sub-agents | written |
| [Agents](concepts/agents.md): model, tools, skills, prompt; the Agents view | written |
| [Tasks](concepts/tasks.md): reusable job descriptions, the Tasks view | written |
| [Skills](concepts/skills.md): procedures agents load, the Skills view and skill inspector | written |
| [Knowledge](concepts/knowledge.md): documents for the agents, indexing, search, the Knowledge view | written |
| Projects, agents, tasks, skills | planned |
| **Reference** | |
| [The `vaf` command](reference/cli.md): run flows from a terminal or cron | written |
| [Configuration](reference/configuration.md): app settings, project `.env`, model aliases | written |
| [Tool reference](reference/tools.md): every tool with its parameters, approval rule and settings | generated |
| Agent, task and flow file fields (complete) | planned (flow fields are in *Flows*) |
| **Examples** | |
| [Arbeitszeugnis](examples/arbeitszeugnis.md): the German example pack (not in the release) | written |
| **Guides** (task recipes, e.g. "process invoices from the inbox") | planned |
| **Developer** (architecture, flow engine, writing tools) | planned |
| [Roadmap](plans/roadmap.md), [flows roadmap](plans/flows_roadmap.md), [triggers roadmap](plans/triggers_roadmap.md), [manual test plan](plans/test_plan.md), [Build a flow: what we learned](plans/builder_journey.md), [release test plan](plans/release_test_plan.md) | kept current |

Each page follows the same order: a one-sentence pitch with an example,
when to use it, a walkthrough, the reference, and "under the hood" for
developers.

## Recent changes

Newest first. Details are in the pages above and in the git log.

### 2026-11-24
- Flow editor: problems inside a closed part are marked on it: the flow's
  header and the Triggers section count them ("⚠ 2 warnings"), a closed
  trigger card shows ⚠ or ✖ with the messages as tooltip. "See the
  marked cards" pointed at nothing when they were closed.
- Flow editor: an input that is a list (`to_addresses: ["a@b.de"]`) is
  shown as `["a@b.de"]` and stays a list when its field is edited; it was
  written back as the text `"['a@b.de']"`, which the tool refused. A list
  typed in brackets is a list. The check's hint for such a text says to
  drop the quotes instead of putting brackets around it.

### 2026-11-23
- Mail triggers: `senders: you@example.com` (or `@example.com`) lets only
  those senders in, each proven by a valid DKIM signature of their
  domain; a forged From line starts nothing, the mail stays in the folder
  with the reason in the Triggers section. The check warns about a mail
  trigger without `senders` in a flow without a review step. New
  dependency: `dkimpy` (with `dnspython`).
- Watch triggers with `items`: new items start one after the other as
  soon as the previous run ended, not one per look (`every`, 15 minutes
  by default); ⚡ *Fire now* takes the next new item and counts it as
  seen, instead of always the first item of the list.
- `list_files`, `move_file`: their folder arguments say they are relative
  to the project folder (`ablage/2026`); a refused folder (`.forge/…`,
  `agents`) says how to write one, and for `.forge/inbox` that new files
  there are a folder trigger's job.
- Tools: `list_files` says plainly what it lists; a tool's short text
  (selectors, the builder's list, `vaf tools`) ends at a sentence instead
  of breaking off in the middle; the watch form shows the whole
  description.
- Docs: a scheduled time missed by less than 2 minutes still runs, also
  with `catch_up: none`.
- Flow check: a key written twice in a flow file (`every:` above
  `every:`) is a warning, as YAML keeps only the lower one. A flow input
  or form field whose name is not letters, digits and _ (`EMail Adresse`)
  is an error that names the name to use (`email_adresse`, the words as
  label); the builder writes such names, and its trial run still reads
  example inputs written in words.
- Docs: a mail trigger's `email_id` no longer finds the mail when
  `move_to` moved it at the run's start.
- Flow editor: a watch trigger shows the arguments of its tool as fields
  (*Arguments of <tool>*, required ones marked, written as `args:`); a
  list argument is a list also for one value. Choosing another tool
  removes the old arguments.
- Dashboard: *Triggers* lists the switched-on triggers of all flows, not
  only the scheduled ones (a mail chat, a folder, a webhook): what each
  watches, next time or last fire, waiting items, problems; a click opens
  the flow's Triggers panel. It replaces *Scheduled*.
- Flows: `smtp_send_email` with its recipients written as fixed values
  (`to_addresses: ["you@example.com"]`) may run with `approve: true` and
  no review step before it, e.g. a mail chat with Trico that always
  answers you; recipients from a template still need a review.
- Flow check: a tool argument that takes a list but gets one text
  (`to_addresses: "{{ inputs.reply_to }}"`) is an error that shows the
  brackets (`["{{ inputs.reply_to }}"]`); the run used to stop at the
  tool with "Input should be a valid list".
- The chat and the waiting badge are told by the server (an event stream
  per project) instead of asking: a job started in the session shown (a
  flow's agent step, another window) appears at once, also one that
  ended before it could be followed; the badge counts again as a review
  or an approval begins or ends, not every 10 s.
- Flows › Run: a run a trigger starts (a file, a mail, a schedule) is
  shown at once, with its result, no refresh needed; a run still running
  or waiting for its review stays shown, with a note. The Triggers panel
  is told by the server (an event stream) instead of asking every 5 s.
- Folder triggers: the folder is written relative to the project's inbox,
  `folder: scans` watches `.forge/inbox/scans`; other folders of the
  project can no longer be watched (`folder: inbox` used to mean
  `<project>/inbox`, easily mistaken for the inbox). The editor's field is
  *Folder in .forge/inbox*.
- Folder trigger: switching it on logs the full path watched and how many
  files there are left alone; a *Fire now* without a new file says why
  (files there before the switch, files `pattern` leaves out).
- Flows › Run: the Triggers panel comes before *Inputs*, as in Edit mode
  (who starts the flow, what a run gets, what it does).
- A flow run's session in the Workbench shows its script, tool and
  decision steps (inputs and result, collapsed), not only the agent
  steps; decision steps are now kept in the session too.
- Mail triggers: `move_to` creates its folder when the mailbox has none
  (it left every mail where it was); a mail that was not moved is a
  warning in the log, not only "started". An agent's `imap_move_email` to
  a missing folder says to create it with `imap_create_folder`.
- Flows: a manual start of a flow with triggers says it was one run and
  that the triggers act on their own (switched in the Triggers panel).
- Fix: in the Blocks editor the section "Flow: name, description, result,
  triggers" closed when a field (a trigger's id) was left.

### 2026-11-22
- Fix: the inspector's preview showed a PDF page shrunk and cut at top and
  bottom; now the whole page, scrolled when taller than the panel.
- New tool `markdown_to_pdf`: a Markdown file as PDF, word for word, with
  Typst's package cmarker (downloaded once); Trico makes PDFs of his drafts
  himself instead of through `document_designer`. `render_typst` keeps the
  markup of a document as `<name>.typ` beside it, so a change is an edit of
  that file; `document_designer` can edit it.
- Docs: an example in [skills](concepts/skills.md#example-an-agent-fitted-to-a-skill),
  an agent fitted to a skill by the builder in the Skills view.

### 2026-11-21
- `vaf bench`: a local server that sends no timings (Lemonade with
  FastFlowLM on the NPU) shows "no timings" instead of the cloud mark;
  the NPU measured in the model benchmarks.

### 2026-11-19
- `read_file` reads JSON and YAML as they are (the files `write_text_file`
  writes and `edit_text_file` changes, a session downloaded as JSON).
- Dashboard › Sessions: a download icon saves a session as JSON, its
  sub-sessions included; the history endpoint gives all turns with
  `max_turns=0` (its description said that of an omitted value, which
  gave 10).
- `vaf bench`: each later model call shows the tokens it added and their
  reading pace, so a slow reader is not taken for a model without cache.
- `write_text_file` with `replace: true` keeps the old version as a dated
  copy beside it (the newest five) and says so, with a word when the new
  text is much shorter: a small model replaced a grown blueprint with a
  new text. Trico builds on a draft with `edit_text_file`.

### 2026-11-18
- Skill `delegate_knowledge`: for a whole book, a long file or a folder it
  offers the flows that read every part (`summarize_document`,
  `synthesize_documents`, `collect_sources`) when the project has them;
  `vaf examples update` brings it to a project that did not change it.
- `get_flow_run`: `save_as` saves a run's result (or a step's) whole as a
  file in the agent's work folder, without the model copying it; pages
  follow the agent's context as in `read_file` (were 6,000 characters).
- `read_file` in a chat: a part is a quarter of the agent's context (was a
  fixed 16,000 characters); a longer file starts with its outline, and
  `section` reads one section by its heading (a long draft is read and
  changed part by part).
- Fix: a scanned PDF with a text layer (a library's digitized article)
  gave only its running headers to the knowledge base and `analyze_pdf_file`;
  such a page now gives its text layer, and a page that is only an image
  goes through OCR also within a PDF of text pages.
- *What the model got* is in parts: the system prompt, each earlier turn
  sent (by number, whole or shortened to outlines), this answer; a line
  says which turns were not sent. The telemetry's line is shorter
  ("📜 Context: 5 earlier turns sent · 3 shortened to outlines · …"); which
  turns were shortened, the dialog's parts say.
- `vaf examples update` names a file the core and a pack share once, not
  once per pack. The flow builder's skill: a script raises on an input of
  the wrong shape (an agent's object where it expects a list) instead of
  skipping it.
- Fix: *Save and run* (a flow with unsaved changes) no longer empties the
  start form; the run gets the inputs typed before.
- New tools `write_text_file` and `edit_text_file`: a draft that grows over
  time as a file in the work folder, changed in parts; Trico has them (and
  `read_file`) and keeps a blueprint or notes as a Markdown file; a turn
  that writes or changes one shows it beside the chat, rendered.
- An error that names a web address (a page VAF could not load, often a
  CAPTCHA) has an *Open in browser* button, in flow step cards and under
  tool calls in the chat.
- Example packs: *text* is English (*Proofread a text*, `proofread_text`,
  agent `proofreader`, before `text_korrigieren` and `lektor`); pack titles
  and descriptions are English; the German *Arbeitszeugnis* pack is hidden
  (`hidden: true`: not listed, still added by name).
- `SECURITY.md`: how to report a vulnerability, what VAF protects and what
  it does not (no login, no sandbox for scripts, projects in one VAF).

### 2026-11-17
- README: a *Status: pre-release* note at the top: what is tested, what is
  less proven, one person per VAF, where problems go.
- Getting started: *Several people on one computer*: one VAF per person
  (installed once for all, data, port and a systemd user service per
  person, a reverse proxy with login in front); projects inside one VAF are
  not secured against each other.
- Several Ollama computers for several VAFs: a balancer in front (what to
  check is in *Getting started* and the roadmap, D4); `VAF_EMBEDDINGS_HOST`
  is planned so the embeddings model can stay on one server.
- Chat: the telemetry under an answer says what of the earlier turns the
  model got (sent, shortened to outlines and which, skills left out, not
  sent), so the history's shortening is no longer unseen.
- Chat: *What the model got* in the telemetry shows the answer's last model
  call word for word (system prompt, shortened history, tool results,
  options, tools); kept in memory for recent answers, not stored.
- Memory: a fact is private to the agent that stores it unless stored with
  `is_private: false` (was shared by default); `memory_list_keys` shows short
  values with the keys, so rules (`rule_…`) are in front of the model from
  the first turn; Trico knows what to share and how to keep rules.
- `openalex_search`: the PDF link comes from any free copy OpenAlex knows
  (a repository, PubMed Central, arXiv), not only from the publisher's
  page, which often shows a CAPTCHA when it has no PDF link; without a PDF,
  a repository's page before the publisher's.

### 2026-11-16
- Getting started: *Choosing models* starts with the models we recommend
  per role (agents, small computers, building, decisions, embeddings),
  from the model benchmarks.
- Model benchmarks: rerankers for the knowledge search measured on the
  Raumfahrt set; `gemma4:e2b` as `VAF_RERANKER_MODEL` is as good as
  Qwen3-Reranker 0.6B and as fast (0.5 s a question), the 4B a little
  better at four times the time. The configuration page notes that
  `~/VisualAgentForge/.env` wins over a variable set in the shell.
- Model benchmarks: decision models as rerankers (`--rerank-decision`):
  `d3:4b` 54/68 on place 1 in 2.2 s, `nimble` 53/68 in 4.7 s, `d3:2b` 51/68
  in 0.9 s, all ahead of the dedicated rerankers.
- In decision steps (*Testsatz messen*, 201 sentences) `nimble` (the
  default) and `nimble-v3:9b` lead, nothing smaller or faster comes close: 63 % exact and a confidence that works as a
  threshold (`nimble-v3:9b`: 94 % right at 0.9 or more); the d3 models are
  hardly ever sure, `clef-flash:9b` works with a threshold of 0.7,
  `tev1:4b` grades too well.
- Knowledge: a reranking model that gives no passage a score (a cloud
  model: Ollama's cloud returns no log-probabilities; or one that never
  answers yes or no) fails with the reason instead of leaving the search's
  order unnoticed; an agent's search keeps its order and logs why.

### 2026-11-15
- Flows: an optional text input left empty is `""`, not `null` (a
  condition `inputs.x | trim | length > 0` saw "None" and sent OpenAlex the
  query "None"); the check reports an input whose label or description says
  "optional" without `required: false` (the builder's extended *Collect
  sources* refused to start without a paper query).
- Roadmap: a third tutorial chapter, rebuilding *Synthesize documents*'
  bottleneck (one call for all sources) into a section per theme.
- Roadmap: a second tutorial chapter, extending *Collect sources* with
  OpenAlex papers through *Build a flow*.
- Model benchmarks: `qwen3.8:27b`, `gemma4:26b` and `gemma4:12b` run again
  (the same Ollama 0.40.16; an update had not been installed): the same
  speeds as before.
- New tool `openalex_search`: scholarly papers from OpenAlex (titles and
  abstracts; open access, year from, reviews only; the PDF link first),
  with the query pattern a Workbench test found fixed in code. No key
  needed; `OPENALEX_API_KEY` in the project's `.env` for a budget of your
  own. Trico and `vaf_default` have it.
- `scrape_website` reads a PDF behind a link (as the knowledge base reads
  PDFs) instead of "No readable text found": articles' full texts, which
  *Collect sources* had dropped as failed. Roadmap: a search strategy for
  *Collect sources* (planned queries, a second round from the first
  results, OpenAlex for papers, with what a Workbench test showed).
- *Synthesize documents*: the check reads page titles with en dashes
  (`… – The Coach Space.md`) and citations in backticks; such a source
  cited would have been reported as missing or unknown.

### 2026-11-13
- *Collect sources*: the inputs say what a good topic is (a question with
  what does not belong) and what good queries are; Trico reads that in
  `list_flows`. The rater sorts out what the topic excludes, pages using
  the word in another sense (church, court, professorship) and dictionary
  entries. A run with the topic "Berufung" alone had kept church pages.
- Trico's file names no single flow any more ("a result often ends with
  its conclusion or a check"); roadmap idea: a bench for Trico with fixed
  questions on a stored run, scored by code.
- A long flow result in the note and in `get_flow_run` (also read as a
  step, `step='report'`) shows its start, its end and its sections, not
  only its first characters: a
  dossier's check and its sources not used stand at the end, and Trico
  had counted sources from the start alone.
- `get_flow_run` with `find`: only the parts of a result holding a text
  (the section under its heading), e.g. one source's summary by its file
  name; checking four left-out sources had cost Trico all six tool rounds
  of paging. `run_flows`: judgements on sources come with a quote.
- Chat: the note about a finished flow says how to read a long result on
  (`get_flow_run` with `start` and `step`), Trico's file says to read a
  result whole before judging it, and *Documents* lists only files the run
  made (a dossier's sources were listed). Trico had explained a dossier
  from its first 1,500 characters, wrongly.
- *Synthesize documents*: the dossier ends with the sources it did not
  use, each with why, and the check reads page titles whole (it had
  reported ends of names such as `5ms.ch.md` as unknown files) and names
  sources neither cited nor given a reason. Existing projects:
  `vaf examples update`.
- Roadmap: flows from the chat as one package: the news at once, a chip
  that opens the run, a chip that shows the result beside the chat.
- `get_flow_run` reads a whole result (`start`) and any step's result
  (`step`), so Trico can discuss what a flow found, e.g. whether a source
  was rightly left out of a dossier; before, he saw 1,500 characters. Its
  text counts as outside content.
- Trico knows that agents, tasks and skills are written in their views
  (*Edit*, the *Builder*) and that a skill is instructions, not a tool; he
  had offered a flow when asked for a skill.
- Flows: coming back to the view opens a newer run of the flow open last
  if it runs or waits for a review, not the older run you had open (a run
  Trico started was hard to find). `start_flow` and `run_flows` name the
  way: *Flows* in the left menu, the *Flow* and *Run* selectors, progress
  in the middle.
- *Synthesize documents* takes the folder as *Collect sources* names it
  (`berufung`; `knowledge/berufung` works too) and all files by default
  (was `*.pdf`; *Collect sources* saves pages as `.md`). Trico had passed
  the folder without the prefix the flow then expected. Existing projects:
  `vaf examples update`.
- Chat: an agent that starts a flow no longer promises to report back (it
  cannot write on its own); it says it learns the outcome with your next
  message. On the roadmap: the news shown in the chat at once, and a chip
  under the start that opens the run.
- Knowledge: a link to a file outside `knowledge/` is no longer indexed
  (*link outside* in the list; one indexed earlier leaves the index on the
  next update). Its text reached the agents through the search, past the
  rule every tool follows.
- Roadmap ideas: the builder looks things up (`knowledge_search` first;
  web search only with the trial asking first), and D9 can start with cli
  scripts; own git tools only if they work without an installed git
  (`pygit2` or `dulwich`, to decide with a spike).
- Example packs: the *Code-Review* pack's description says what its flow
  is: *Research with review*, an example of a review step and a condition,
  not a code review (that is roadmap D9).
- Roadmap: D9 Git, flows around code: read-only git tools and a flow
  *Review a branch* first, changes in a worktree of VAF's own later.

### 2026-11-11
- Model benchmarks: two cloud models as builder reference: `beam:cloud`
  built all three requests right in about five minutes, `glm-5.3:cloud`
  the most careful *Collect sources*.
- Model benchmarks: `glm-5.3-flash:cloud` built all three requests right
  in under seven minutes, in places more thoroughly than beam, at a fraction
  of glm-5.3's price.
- Model benchmarks: `glm-5.3:cloud` built *minutes* right too, its draft
  filling 99% of the builder's context; costs from Ollama's usage page.
- Model benchmarks: `qwen3.8:27b` with `think: xhigh` builds *reminders*
  with more care in the details, in twice the time.
- Model benchmarks: the recommendation at the top names the cloud builders
  (`glm-5.3-flash:cloud`, `beam:cloud`), what goes to the cloud, and what
  did not make local building better (more thinking, bigger models, more
  memory at the same bandwidth).
- Roadmap: two ideas from Row-Bot under tool hardening: approval levels with
  a list no agent file can waive, secrets in the system keyring.
- Flows: a run goes on only with the flow it started with. Changed while
  it waits at a review, after a pause or a failure, *Submit* and *Resume*
  say so instead of going on (a step added before the review would
  otherwise run after the approval); *Restart from a step* takes the new
  version.
- Knowledge: `vaf_knowledge_analyzer` (project template) has `list_files`
  and lists the files of a knowledge folder; `knowledge_list_structure`
  names only folders, so "which articles are in sources?" had no answer.
  Existing projects: `vaf examples update`.
- Chat: earlier turns stay whole while they fill at most half of the
  agent's context (`VAF_HISTORY_CONTEXT_SHARE`); beyond that older tool
  results become outlines (first line, headings, list lines, JSON keys)
  instead of their first 500 characters, and listing tools (`list_flows`,
  `list_files`, `knowledge_list_structure`) start with a head line an
  outline keeps. Trico had read a cut flow list as complete.
- Chat: a flow Trico (or any agent) starts says where to follow it, in
  *Flows* in the sidebar; models had pointed the user to the panel beside
  the chat, where flows never show. A button *Open run* is on the roadmap.
- Roadmap: *Collect sources* with less noise (Trico writes specific
  queries, the rater sorts out pages that only share the word).
- Model benchmarks: `muse-glimmer` built *sources* and *reminders* right,
  *minutes* broken (a loop's result read as keyed by the step's id), in
  12 to 15 minutes each; `lfm2.5:24b` built none of the three (it does not
  write the flow format).
- `flow_authoring` and the flows page say what a loop's result holds: per
  item the last step's value itself, not keyed by the step's id
  (`gemma4:31b` read each search as `{'web_search': …}` and found no hits).
- Model benchmarks: ten models built *Collect sources*; four flows right
  or working as asked (`qwen3.8:27b`, `ripple-preview`, `qwen3.6:35b`,
  `gpt-oss:20b`), `gemma4:26b` with smaller limits than asked, five broken
  or none.

### 2026-11-10
- Flow check: a task input declared in `input_variables` that its prompt
  never uses is an error ("the model never sees it"); a builder's task
  said "You receive a source text" without `{{ text }}`.
- Flow check: `{{ loop.item }}` (as other flow tools write the current
  item) is an error that names the loop's `item_var`, before any trial; a
  run's error says it too. `flint` kept writing `loop.item.url` through
  three corrections of *Build a flow*.
- The template's agents no longer set `draft_num_predict: 4`: each model
  uses its own value (gemma4 3, nemotron-3.5-lightning 2; for gemma4:12b
  3 and 4 measured equally fast, nemotron faster with 2). Existing
  projects keep their agent files; `vaf examples update` or removing the
  line brings the change.
- `load_skill_profile` answers a preloaded skill with one line ("already
  in your system prompt") instead of its instructions again: as builder,
  `nemotron-3.5-lightning` loaded the four preloaded skills 25 times in
  one build until the context ran out (no flow in three requests).
- Model benchmarks: `qwen3-coder` as builder: 2.5–12 minutes a request,
  no flow that does its job (without thinking, speed does not make a
  builder).
- The German example pack *Arbeitszeugnis* has a page of its own,
  [examples/arbeitszeugnis.md](examples/arbeitszeugnis.md) (moved from
  the skills page); the concept pages use neutral examples and link it.
  It will not be in the release; example packs are to become installable
  from outside VAF ([roadmap](plans/roadmap.md)).
- Knowledge: a file or page added while an index update runs is indexed
  right after it (a run reads its file list when it starts; before, a
  flow's sources after the first waited for *Update index*).
- *Collect sources* reads the pages four at a time (`concurrency: 4` on
  `fetch`: only the network is waited for).
- Model benchmarks: `glm-4.7-flash` (no prompt cache in the bench, but in
  the chat; cause open), `nemotron-3.5-lightning` (as fast as `gemma4:26b`, right), `flint` (as fast as `gemma4:26b` warm, right), and `ripple-preview` (65B, fits in 64 GB, 5 tok/s).
- Model benchmarks: `OLLAMA_NUM_PARALLEL` with long prompts (*Collect
  sources*: 1.15 with two slots, nothing more with three), `gemma4:e4b`
  against `gemma4:12b` as source rater, and the memory a slot costs for
  gemma4 (0.6–0.8 GB at 32k, measured).
- Flow run notes for the chat that started a run are written under a
  thread lock: an asyncio lock bound to one event loop lost a note now
  and then (seen on Windows CI).

### 2026-11-08
- Agent inspector: a *System prompt* chip shows the system prompt as a run sends it (in the chat
  or as a task / flow step), built by the same code, with a list of what VAF
  adds to the agent file and why. `RECORD_SYSTEM_PROMPTS=true` in a
  project's `.env` keeps each turn's system prompt; run records show it
  once per distinct prompt (off by default: it can be long).
- Outside content is framed as data: results of tools that bring text from
  outside (files, web, mail, search, knowledge, a sub-agent's answer) reach
  the model as `<external_data> … </external_data>`, with a rule in the
  agent's system prompt; the tool reference and picker mark these tools.
  A task's inputs too, whatever fills them in a flow (form, trigger,
  script, earlier step): a placeholder on a line of its own reaches the
  model as `<external_data input="…">`; one inside a sentence (a name, a
  language) stays as it is.
- `memory_store_fact` asks for approval once outside content is in the
  conversation, so a planted instruction cannot become a lasting fact
  unseen; the approval card says why it asks. Following the heise article
  on secure agent architecture ([tools](concepts/tools.md#outside-content-and-lasting-facts)).

### 2026-11-07
- Builder journey: the meeting date in three change requests (ask when
  missing, a silent mistake in the builder's script, always confirm).
- Unsaved flow edits survive leaving the view and reloads (restored in the
  editor), and starting a run with them asks: *Save and run*, *Run the saved
  file* or *Cancel*. A build taken over and not saved ran the old flow.
- Inspectors: the file editor fills the panel down to its bottom (it was
  too short in the task inspector and ran out of the frame in others).
- The agent's token estimate counts preloaded skills whole (`preload_skills:
  true`; `vaf_builder` was off by 7,700 tokens); after *Measure* the chip
  shows the measured count.
- The Arbeitszeugnis test set (`zeugnis_testsatz.csv`) is a work file too: in
  the workbench, the flow's input a file field.
- The serial letters' example contact list is a work file: in the workbench
  (`.forge/workbench/examples/contacts.csv`), not in `knowledge/`; the flow's
  input is a file field. A pack's `workbench/...` files land there.
- Agent and task inspectors: the flows using the file and the agent's token
  cost are chips in the header ("3 flows", "≈ 1,288 tok · 4 %"); a click
  shows the details and *Measure*; the editor gets the room.
- *Build a flow* leads the flow list (where new flows come from).
- Builder journey: a foreword on what the page is (observations from real
  runs, not statistics) and why the check is the builder's real value.
- Builder journey and model benchmarks: the meeting flow built in one go
  with deadlines; `gemma4:12b` extracting found 7/7, 7/10 and 26/29 with
  nothing wrong.
- Flow inspector: fields only for choices (the result step as a list of the
  top-level steps, the session history); name and description are typed
  in the file, which now gets the room.
- The flow check: an input with `default: ""` must say `required: false`
  (the start form refused it empty).
- The inspector's text editor wraps long lines; the block editor's library
  shows "Tools" once above the tool areas, then only their names.
- Deleting a flow offers to delete its tasks (ticked) and agents (not
  ticked: they also work in the chat) that no other flow uses; the agent
  and task inspectors say which flows use them.
- Narrower sidebar (as wide as *Knowledge* needs, 220 px): the room goes to
  the inspector, for editing agents, tasks and texts.
- Form fields of `type: file` (start form and review steps): upload a file
  or pick one from the workbench; the run gets it in its work folder (the
  start form's uploads go to `.forge/workbench/uploads/`).
- Skill `flow_authoring`: the Knowledge reading recipe (outline, windows,
  merging) only for a document that does not fit; one that fits is read
  whole wherever it lies.
- *Build a flow*: the check names a task or agent file the draft brings but
  no step uses (Take over all would save it); an example input given as just
  a value goes to the flow's first input.
- *Build a flow*: the outline under the result shows each agent step's
  model and "thinking off"; two new design questions (thinking and the large
  model only where it judges; fixed formats by scripts).
- *Build a flow*: an example input given as just a value now reaches a flow's
  only input also when the builder gave that input a default (the trial
  did not start).
- Triggers of a queue (folder, mail, watch, after, knowledge): a run waiting
  for its review no longer holds up the next item, so the model does not
  idle while you read; schedules still skip.
- Folder triggers may watch `.forge/inbox/...` (git ignores `.forge`):
  scans and transcripts stay out of the project's history; the examples
  use it.
- Model benchmarks: two meetings of another kind (`strategie_meeting.txt`, `crm_meeting.txt`,
  written by Gemini) with their tasks; the builder's meeting flow found 7 of 7
  and 9 of 10.
- *Build a flow*: the building blocks give each agent's model; the skill
  `flow_authoring` asks for a model per step (the judging step large with
  thinking, the rest small without, loops `concurrency: 2`), a merging step
  only for several parts, and a script to read back a fixed format.
- Model benchmarks: `OLLAMA_NUM_PARALLEL=2` works on Vulkan (factor 1.8 for
  short calls in a loop with `concurrency: 2`); embeddings models get one
  slot regardless.
- Model benchmarks and builder journey: the meeting flow in one part with a
  model per step (31b or 26b extracting with thinking, e4b for the rest,
  mails in parallel): as fast and as good as the best chat.
- The builder panel remembers its last run per flow across reloads (per
  project and browser): a long build's result still goes into its flow.
- *Build a flow* beside a new, empty flow: the builder gets the flow's name
  (new input *Name of the new flow*) and the flow taken over keeps it, so
  no second flow of the builder's naming.
- *Build a flow*: the building blocks mark an agent with `think: false`
  "thinking off"; the skill has the builder copy it with thinking on for
  a step that judges a whole text.

### 2026-11-06
- Builder journey: the checked second pass, the cut-off builder, and the
  meeting in one chat with thinking (no edge for parts while a text fits).
- Skill `flow_authoring`: a text that fits the context goes whole to one
  agent with thinking on; parts only for what does not fit (a meeting in
  parts lost corrections and left duplicates).
- Model benchmarks: the long meeting with a second pass (worse) and in one
  chat with thinking (e2b, 12b, 31b: 28 of 29); one part with thinking
  while the transcript fits.
- *Build a flow* with a flow to change: the corrections get that flow
  too and keep what the request does not change (one rebuilt the review's
  buttons and renamed steps from a cut-off draft); `vaf_builder` has
  `num_ctx: 65536` (a changed flow plus thinking filled 32k); an answer
  that ends inside its code block is reported as cut off, not as "no
  flow file".
- Block editor: the action library's groups fold (the steps open, the
  tool areas closed until opened; a search opens what it finds).
- Two weekly meetings follow the long one (`bench_data/serie_2.txt`,
  `serie_3.txt`): tasks done, moved, dropped, taken on; the state after
  each is on the model benchmarks page, for a flow that keeps a task list
  over weeks.
- Flows: leaving the editor with unsaved changes offers *Save* (before:
  only *Discard* or *Keep editing*), and *Take over all* says that a run
  starts the saved file. A flow taken over from the builder and run
  without saving ran the old file.
- [The builder journey](plans/builder_journey.md) has a second story: which
  models build flows (measured), the minutes challenge, a change request
  the check got in the way of, and a flow against a chat; next, two passes.
- A long made-up meeting for the minutes flow (five people, about 3,900
  words, 29 tasks; `bench_data/besprechung_lang.txt`) with more traps: a
  task handed over, a date corrected and said wrong again, an open task
  someone takes on, tasks the summary leaves out.
- Build a flow: a change request that touches only a task or an agent
  ("Im Task extract_meeting_tasks: …") may be answered with just that
  file. The check used to ask for a flow file and took the flow being
  changed for another flow using the task (a copy `_v2` demanded); it now
  checks the answer with the flow as it is.
- New tool `read_file`: any document the knowledge base reads (text,
  Word, PowerPoint, Excel, OpenDocument, PDF, HTML, e-books) as Markdown,
  without indexing it, from the work or knowledge folder. A flow gets the
  whole text, a chat 16,000 characters per call. The knowledge base and
  the tool share one conversion.
- `vaf bench-build --task minutes`: a harder request, tasks from a
  made-up meeting transcript (parts, merging, a review that edits the
  list, one draft per person, tasks nobody took on); what a right flow
  does is on the [model benchmarks page](reference/model_benchmarks.md#the-minutes-challenge).

### 2026-11-05
- Rufus is now **Trico**: Amazon's shopping assistant is called Rufus. The
  built-in agent `trico` (his own session `trico`) brings three together,
  the model's judgment, the tools' work and your decision. A project copy
  `agents/rufus.md` stays an agent of the project, now beside Trico.

### 2026-11-03
- First start: choose a size (*Small*, *Standard*, *Large*) or each model
  yourself. *Large* takes `gemma4:26b` for the agents and `qwen3.8:27b`
  for the builder. The builder has a setting of its own,
  `VAF_BUILDER_MODEL` (`model: default-builder`); unset, it is the default
  model, as before.
- [Model benchmarks](reference/model_benchmarks.md) start with a choice per
  role: `qwen3.8:27b` builds flows (six of six right); without its memory
  build on another computer or with a cloud model, and run the flow on
  the small one.
- Build a flow: a step list after the frontmatter without `steps:` is
  repaired too; an answer with no flow in its code blocks says so; an
  agent the draft names and does not bring gets "A new agent: write it as
  an agent file of its own".
- Flow check: an empty answer says so (and that a thinking model may have
  used up its context), instead of "steps: Field required".
- Build a flow: a frontmatter closed before `steps:` is repaired (the
  `---` moves after the steps), with a hint. gpt-oss:20b wrote one, and
  the check read its whole answer as YAML for three rounds.
- Flow check: a script step whose name is no function of the flow, no
  file in `scripts/` and no program on the PATH is an error. Before, it
  passed as a command (a builder named "built-in helpers" VAF does not
  have) and failed only in the run.
- `vaf bench`: the note on calls the cache did not serve also finds prompt
  2's first call (same session) reading the whole history again
  (devstral-small-2: 46.9 s for 30 new tokens). Its row is on the
  [model benchmarks page](reference/model_benchmarks.md).
- Agents: which thinking levels a model knows, `ollama show` lists
  (qwen3.8:27b: `false`, `low`, `medium`, `xhigh`; qwen3.6:35b only
  `false, true`); "qwen knows only on/off" was true of qwen3.6 only.
- Flow check: a review answer that changes nothing is a warning: a form
  field no later step reads, buttons no `condition` reads (*cancel* ran
  the same steps as *OK* in a built flow). A warning alone starts no
  correction round of Build a flow.
- `vaf bench-build`: the `sources` request no longer finds the example
  *Collect sources* (flow, `source_rater`, `rate_source`) in the bench's
  project; builders copied them. The first results are on the
  [model benchmarks page](reference/model_benchmarks.md#as-flow-builders-vaf-bench-build-2026-11-02):
  qwen3.8:27b drafts the right flows; "0 errors" does not mean right.

### 2026-11-02
- Flows: a helper function defined inside another one in a flow's Python
  block is no longer taken for a script of its own (a warning about
  `is_list` and three more on every load of the example flows).
- Task `write_dossier`: the question and the rule on its language come
  again at the end, after the sources. Small models (gemma4:e2b, e4b)
  wrote in the language of the English summaries they had just read, not
  of the German question at the top.
- Task `write_dossier`: no example file name and no labels a model can
  copy. gemma4:e2b cited the example "(Calling_2021.pdf)" as a source and
  put "— the question it is about" into its title; the check caught the
  name.
- *Synthesize documents*: the check reads file names written with other
  hyphens (gpt-oss:20b uses U+2011) or shortened (`behavsci-13-00684`
  for `behavsci-13-00684-with-cover.pdf`); before, it found none cited
  and took the names' digits for numbers. Three
  models compared on the flow on the [model benchmarks](reference/model_benchmarks.md) page.
- New command `vaf bench-build`: the same flow requests (*Collect sources*,
  payment reminders from a CSV) built with *Build a flow*, each model as
  `vaf_builder`, unattended; a report with minutes and the errors per
  check, and every built flow with its run record next to it. See
  [measuring builders](reference/cli.md#measuring-builders).
- `vaf bench` notes two things by itself: a model whose chat template
  leaves the tools out (deepseek-r1:32b got 1,225 prompt tokens where the
  tools alone make more, and never called one) and calls that read the
  whole prompt again instead of taking its start from the cache
  (mistral-nemo). New page [model benchmarks](reference/model_benchmarks.md):
  nine models on a Ryzen AI Max 385, and what the numbers show.
- *Collect sources*: the rater counts a source on one part of a topic of
  several parts as useful and names the part ("Berufung, Job Crafting und
  Arbeitswerte": a paper on work values alone was turned down).
- Models: the docs recommend Ollama's own tags again (`gemma4:12b`, with
  about 19 GB to spare `gemma4:26b`). The community builds with
  multi-token prediction (`bvassie/…-mtp`) can no longer be pulled, and
  Ollama's `gemma4:12b` has a draft head now: 41–46 tokens/s writing on a
  Ryzen AI Max 385 like the MTP build (48–51), `gemma4:12b-it-qat` without
  one 23. `gemma4:26b` (a mixture of experts, also with a draft head) is
  faster still: 53–60 tokens/s, the bench in 31 s instead of 50.
- Run record: the times in the tool call tables were an hour early (CET):
  SQLite gives the log's UTC times back without their zone.
- *Build a flow* changes the agents and tasks a flow uses: with *Flow to
  change* it gets their files, a changed one comes back under the same
  name, the check names it with a warning ("replaces
  agents/source_rater.md"), and **Take over all** saves over it (git keeps
  the old version). Before, a file of an existing name was an error, so
  "give source_rater think: false" could not be done (the builder put it
  on the step instead). A file another flow uses too is not changed: the
  change goes into a copy (`rate_source_v2`) that this flow uses; merging
  is yours, after comparing. VAF's own agents and tasks stay out of reach.
- Flows: a field no step has is an error (it was ignored). *Build a flow*,
  asked for `think: false` on the source rater, wrote it on the agent step;
  the check found nothing and the step changed nothing. Now the check says
  it belongs in the agent file; a typo gets a *Did you mean*. A flow file
  with such a field no longer loads until it is fixed.
- Builder panel: **Open the build run** opens the run of *Build a flow* in
  a new browser tab (`/?flow=vaf_build_flow&run=<id>`), every card and the
  run record, while the editor with the new flow stays in the first tab.
- New example flow *Collect sources* (pack *text*): search per query, read
  each hit, drop failures and short pages by code, one rating per page by
  an agent without tools (`source_rater`, task `rate_source`), a review
  table where you choose, then `knowledge_add` for what you kept. Drafted
  by *Build a flow* (qwen3.8:27b), extended by hand: `think: false` on the
  rater, `on_error: collect` on the rating loop.
- Flows view: a flow opened by any way (a new flow, one taken over from
  the builder, the selector) starts its runs in a session of its own. A
  session picked with another flow's run stayed selected: a flow built
  with *Build a flow* ran in the builder's session and work folder.
- Skills `flow_authoring` and `agent_authoring`: a tool-free agent that
  judges one item per loop pass gets `think: false`. The source rater
  *Build a flow* wrote for *Collect sources* thought 500 to 1,200 tokens
  for four JSON fields, 32 times: most of a 29-minute run.
- *Pause* takes effect inside loops and sub-flows: the run stops after the
  step running now, not after the whole loop. A loop over four documents
  went on for minutes after *Pause* and slowed a second flow on the same
  model; now it stops after the current agent call. Parallel iterations
  finish their step, nothing is cancelled; *Resume* replays what finished.
- Run record: each agent call shows its speed, prefill and generation in
  tokens per second (and a model load over half a second). A run of
  *Synthesize documents* took 23 minutes instead of 8 with the same
  tokens: a second flow ran on the same model; the speed shows it at
  once.
- Task `write_dossier`: the parts on contradictions and open questions
  get a heading in the language of the question (gemma4:12b copied the
  English names), contradictions include different definitions, and open
  questions come with an example of what not to write and what to write
  ("report_2023.pdf says nothing about costs" is none; examples
  from another field, so a test question is not answered by them).
- *Synthesize documents*: an overview's headings go below its file name in
  the sources (`### Key points` under `## a.pdf`), and the check says "No
  numbers in the dossier." instead of "All 0 numbers".
- Chat telemetry: the context bar shows the fullest model call of the
  turn, as the flow steps do. It added up all calls, and every tool round
  sends the whole conversation again: "what is today's date?" showed 29 %
  where the context held about 15 %, Trico on *Build a flow* (four calls)
  82 %. A line says how many calls the turn made.
- README: n8n and Dify in the comparison, and an example of what sets VAF
  apart: a dossier from local documents (chat with documents, NotebookLM
  style apps, PaperQA2 and GraphRAG, building it yourself, and the
  example flow *Synthesize documents*).

### 2026-11-01
- `load_skill_resource` reads long Markdown files by section: over about
  4,000 tokens it gives the outline (headings with their size), `section`
  loads one. Trico asked "what is Build a flow?" loaded the whole page on
  flows (16,000 tokens) for an answer from 600 of them (52 s of prefill
  on gemma4:12b; the 106 % the chat showed was a sum, see 2026-11-02). The docs have
  headings where they lacked them (*Writing flows with the assistant* with
  one per way, one per day under *Recent changes*); a test keeps every
  section under one read. The help's page map names *Build a flow*.
- New page [Build a flow with small models: what we learned](plans/builder_journey.md):
  the test runs of *Build a flow*, what each failure changed, models per
  role, and how *Synthesize documents* went from a draft to an example.
- *Summarize a document*: the overview's open questions are about what the
  document covers; that it says nothing on part of the focus is one
  sentence in its short form (a run spent every overview's open questions
  on it).
- New example flow *Synthesize documents* (pack *text*): a dossier on one
  question from all documents of a knowledge folder. A loop runs
  *Summarize a document* per document (overview only), an agent without
  tools writes the dossier (task `write_dossier`: sections across the
  sources with the file name on every statement, contradictions, open
  questions). At the end code checks the dossier: numbers that are in no
  summary, file names that are no source, sources it never cites. Designed
  with *Build a flow* (qwen3.8:27b), extended by hand.
- The example flow *Summarize a document* leaves out reference lists
  (References, Literaturverzeichnis, …: model calls that say nothing about
  the focus) and has the input `with_parts`: off, the report is the
  overview alone, for a flow that combines several documents.
- The check knows when a script returns text (a string, f-string, `str()`,
  `"…".join()`) and reports a field of it; *Build a flow* repairs a field
  of a list or text result (`steps.paths.results` → `{{ steps.paths }}`)
  with a hint, the mistake gemma4 kept through two corrections.
- *Build a flow*: the design review's concerns stand on top of the result;
  `vaf_flow_reviewer` runs without thinking (it took 540-640 s); the
  checklist no longer asks what the check reports. A correction keeps the
  flow when an example value names a folder or file that is not there,
  and file tools name the folders where one is missing.
- *Build a flow* repairs a flow whose frontmatter lacks its closing `---`
  (it adds the line before the ```python block and says so); the whole
  answer was taken as the flow before, with a YAML message no model could
  act on.
- A list given to a text input (a start form, example inputs) becomes one
  item per line (it was `"['a', 'b']"`), and `{{ x | string }}` stays text
  (a list-like text was read back as a list). The check knows the fields
  of a loop's results: `{% for r in steps.rate %}` and `over: "{{
  steps.rate }}"` get the fields of the loop's last step (`r.evaluate.title`
  is an error: each item is the task's answer itself).
- Trial run of *Build a flow*: a failure inside a loop with `on_error:
  collect` (a paywall) is counted in the summary, not reported as an error
  (it cost qwen3.8:27b a correction round), and such loops are tried on
  five items instead of two.
- *Build a flow*: the result names what the trial run did (what ran for
  real, what as a sample); the design review sees what the flow's tools
  give; the check hints at `{{ … }}` in a new agent's prompt (agent prompts
  are not filled with values). `websearch` without hits gives an empty
  list instead of an error (the search library raised).
- *Build a flow* and its tasks are **built in**, like `vaf_builder` and
  Trico: every project has them and they improve with every update, no
  `vaf examples update` needed. Saving one makes a project copy (marked in
  the Flows view and the task inspector); deleting the copy resets it.
  Older projects' copies count as project copies: reset them.
- A flow's frontmatter ends at a line that is just `---`: a Markdown table
  (`| --- |`) in a review message cut it before, and the steps after it
  became documentation (they never ran, the check never saw them).
- The flow check reports a field in the wrong step (`on_error: collect`
  on a tool step) and goes on checking the rest of the flow in the same
  round; for `on_error` it names the loop the field belongs to.
- The design checklist of *Build a flow* asks whether a loop over data
  from outside survives one broken item (`on_error: collect`); existing
  projects get it with `vaf examples update`.
- *Build a flow* reads a flow in three backticks with its ```python block
  inside (the inner block's fence no longer ends the flow, which lost its
  scripts), and the check reports a `python` script step whose function
  no block and no `scripts/<name>.py` defines.
- Trico says only what he did (a search, a checked link, a remembered
  fact is a tool call in the same turn), gives links only from tool
  results, answers first without praise or sprint plans, and knows why
  flows, not delegation, make data fit a local model (`list_flows` before
  "there is no flow", `vaf_help` for how VAF works).

### 2026-10-31
- New tool `knowledge_add`: a web page, a file behind a URL (PDF, EPUB,
  …) or a work file into `knowledge/`, indexed in the background, after
  approval. Trico has it ("take this page into Knowledge"), his welcome
  panel lists it.
- *Build a flow*: a new task or agent named like one the project has is an
  error (Take over all would keep the old one); the skill `flow_authoring`
  says what the example *Summarize a document* does right (titles through
  to the result, `on_error: collect`, a summarizer that keeps to the text).
- *Build a flow* has a **trial run**: with example inputs (a field in the
  builder panel) a draft without check errors runs on them, reading tools
  and its Python scripts for real, agents, sending and reviews as samples;
  what fails goes into the next correction. `check_flow_draft` takes them
  as `example_inputs`; for a flow with one input the value alone will do.
- Every tool for flows says what it gives (*text: …* or its fields; a
  test keeps it so), fields that need an argument say which (the check
  reports `email.body` without `include_body: true`), and tables are no
  longer cut at 100 rows in a flow: more is an error that says how to read
  them in ranges.
- `knowledge_file_outline` always gives `windows` (without `max_chunks` in
  portions of up to 50 chunks): a flow looping over them without it failed.
- Knowledge tools in flows: `knowledge_file_outline` names its fields
  (sections, windows), `knowledge_fetch_chunks` and
  `knowledge_fetch_context_window` say they give text, so the check
  reports `steps.read.text`; a context window beyond 10 chunks is an error
  in a flow instead of a cut-off chapter. The skill `flow_authoring` says
  how to read a document part by part (outline, windows, fetch_chunks).
- *Build a flow* has an optional **design review** (experimental): a
  checkbox in the builder panel (start option `design_review`); the new
  built-in agent `vaf_flow_reviewer` answers the design checklist (✓ ⚠ ?
  with a reason) beside the questions in the result. Existing projects get
  it with `vaf examples update`.
- *Build a flow* knows divide and conquer: the skill `flow_authoring` names
  it (prepare in a script, one agent call per item in a loop, join in a
  script) with a rule of thumb for the context; the building blocks give
  each agent's `num_ctx`, and the design checklist asks whether each agent
  step gets one piece rather than all the data.
- Agent steps in a flow show what they cost: the card's header how full
  the context got (`ctx 22 % of 32,768`, ⚠ from 85 %), opened the tokens,
  model calls and where the time went; *Build a flow* shows it per round.
- The flow check flags `rows: 100` on `analyze_tabular_file`: `rows` picks
  row numbers (`0-99`), a single number reads that one row.

### 2026-10-30
- *Build a flow* is protected: the builder panel beside it makes a new flow
  (its result went into *Build a flow* itself before, and one *Save* lost
  it), and it and its two tasks cannot be deleted in the UI.
- **Take over all** under a build's result (builder panel and *Run*): saves
  the new task and agent files, never over an existing one, and puts the
  flow into the editor, unsaved; one click instead of three trips through
  the inspectors.
- `analyze_tabular_file` with `rows: 500` (meant as a count) selected row
  500 and returned no rows, so a built flow found nothing; a single row
  number past the end is an error now that says `rows` selects row numbers
  (a range past the end stays empty, for paging).
- `output:` naming a field of a step's result (`output: result` for a
  script returning `{"result": ...}`) says which step has it and how to
  write it (`"{{ steps.final_result.result }}"`).
- The draft check reads a code block closed at the end of a text line
  (`</code>````) or not closed before the next file's block; it took the
  next file (an agent) into the task before and reported the agent missing.
- The flow check knows what loops and inline scripts return: a loop's
  result is a list, a script returning a list or a dict with fixed keys
  has those fields (gemma4:26b's reminder flow passed with
  `steps.filter_overdue.overdue_list` and `steps.loop_overdue.results`,
  both of which would have failed the run).
- The project **README** puts flows first: a flow that builds flows,
  blocks, run records; new screenshots of *Build a flow* beside the block
  editor and of Trico's panel.
- **Sidebar** with a focus: first what you work with, Trico, Knowledge and
  Flows; below a line **The Forge**, the workshop: Workbench, Agents,
  Tasks, Skills. The first start opens Trico (the Workbench in a project
  without him). See [getting started](getting-started.md#the-sidebar-what-you-work-with-and-the-forge).
- **Beside Trico** a panel says what he can do (following his file; a
  click puts a question into the message field) and where the project
  stands (documents, own flows, what waits); a document he makes or the
  knowledge file he answers from replaces it by itself. Trico knows the
  panel and points users to *Build a flow* for jobs no flow does yet.
- Flows: the inspector beside a flow shows that flow (or the shown run's
  result) instead of the file of `vaf_default`; a new, empty flow opens the
  builder there.

### 2026-10-29
- The agents VAF ships start with `vaf_` like `vaf_builder`: `vaf_default`,
  `vaf_slim`, `vaf_max`, `vaf_image_analyzer`, `vaf_session_summarizer`,
  `vaf_knowledge_analyzer` (were `default_agent`, `default_slim`, …). A
  project made before keeps its files; flows and skills there still name
  the old ids. `trico` and the agents of the example packs keep their names.
- **The builder corrects its own flows:** `vaf_builder` checks a flow draft
  with the new tool `check_flow_draft` before it answers and fixes the
  errors (at most three rounds; the same problems twice: it stops and names
  them). The flow check names the closest known name for an unknown agent,
  task, tool, argument or step. Under an answer whose flow still has errors,
  *Send the problems to the agent* sends them as your message.
- Builder corrections, after a real session: the check of an answer takes
  its task file along (a broken one is named with its YAML mistake and a
  hint, not reported missing; a good one is checked against the step), a
  task file whose YAML does not load is still offered to the inspector,
  and a correction with more errors than before is told to go back and
  change only what the first error names.
- The **builder panel** in the flow editor (*Edit › Builder*) runs *Build
  a flow* instead of a chat: describe, *Build*, watch the rounds (draft,
  checks with their errors, corrections, seconds, model), then take the
  result into the blocks; the open flow goes along when it has steps. The
  chat with `vaf_builder` stays in the Workbench.
- *Build a flow* ends with a **design checklist**: the draft's steps as
  facts (what runs on a model with how many tools, what a loop goes over,
  where a person reviews) and questions to check them against (a model
  only where judgment is needed, the right loop, a review before changes,
  the values); the questions are `DESIGN_CHECKLIST` in the flow, yours to
  change. `check_flow_draft` returns the facts as `outline`.
- Code written into a script step's `script:` field (it would run as a
  shell command) is an error naming the fix: a ```` ```python ```` block in
  the body, `script: <function>`. *Build a flow*'s request field says that
  a few lines of example data show the builder columns and formats.
- Python in a template or condition (`len(x) > 0`, `str(x)`) is an error
  naming the Jinja way (`x | length`); it said "unknown variable, use
  inputs.len" before. `flow_building_blocks` shows short defaults
  (`folder="INBOX"`), so an argument's meaning shows (the folder the mail
  is in, not the trash).
- `approve: true` with no review step before it is an error: the tool
  would run unasked (in a comparison of four builder models, two deleted
  and moved mail this way). `imap_create_folder` on a folder that exists
  is fine, so a flow can create its folders on every run.
- When a step names a task or agent that the draft's own file calls
  differently (qwen3.8:27b: `name: Mails einsortieren`, step
  `task_id: classify_mails`, three rounds of the same answer), the check
  says what the file is saved as and the two ways to match; the authoring
  skills say a task's `name` is its id.
- Two more of our own, from a gemma4:26b run: the check now reads a code
  block the model did not close up to the end (as the chat does; it took
  the whole answer as the flow before), and form `options: [yes, no]`,
  which YAML reads as true and false, are the words, as with a decision's
  criteria.
- *Build a flow* quotes a value with `: ` that breaks a file's YAML itself
  (every model did this in every run, and it hid the other problems for a
  round) and reports it as a hint; in a chat it stays an error.
- The builder writes a **new agent** along when none of the project fits a
  step (text work: an agent without tools), as the third file of its answer
  next to flow and task; the check takes it as existing and checks its
  tools, *Build a flow* and the chat offer it to the agent inspector.
- Flow check of a draft, after the next real run (2 → 2 → 1 errors): a task
  the draft brings counts under the file name the task inspector saves it
  as (`name: Categorize Emails` is `categorize_emails`; it was reported
  missing in every round, a fix the model could not make), and invalid
  header fields (`inputs`, `output`) no longer hide the steps' problems
  until the next round.
- **Build a flow** takes the project's names instead of guessing them (a
  real run had 11 errors: an agent of a pack not installed, made-up tool
  arguments): its first step, the new tool `flow_building_blocks`, lists the
  project's agents, tasks, flows and tools with arguments and data fields
  for the draft and each correction; `flow_authoring` names no example
  agents any more. The flow check knows the fields of a tool's data: a loop
  over `steps.mails.emails` that takes `email.id` (not `email_id`) is an
  error, also in the editor.
- **Build a flow** (`vaf_build_flow`, in every new project): the builder's
  self-correction as a flow, because models like gemma4:26b do not call
  `check_flow_draft` on their own. Draft, check, up to two corrections that
  get only the last draft and its problems, a result with the flow and its
  task; **→ Flow editor** / **→ Task inspector** under a flow run's result.
  `check_flow_draft` works in flows (data) and takes a whole answer.
- `vaf_builder` knows decision steps: its skill `flow_authoring` has a
  section with an example (the three kinds of question), how to refer to an
  answer (`steps.triage.team.confidence`), routing by confidence with a
  review for the unsure ones, and sorting first.

### 2026-10-28
- **Block editor for flows** (*Edit › Blocks*, after Apple's Automator):
  each step a block with a title, its settings, and IN → OUT columns of
  pills (where each input comes from → what the step calls it; the result
  and its fields), coloured by origin; loops and conditions
  holding their steps up to their end, an action library (steps, tasks,
  tools) that adds at the blue line, and a new step's inputs filled in
  from what comes before it (also when its task, tool, flow or script is
  chosen in the block; a new script gets its own function). A task in a
  sub-folder is now set by its id in both editors (it was written with
  its folder and not found). Blocks move with the mouse; the library has
  steps and tools (a task is chosen with its agent); a new flow starts
  without steps and opens in the inspector too. A first block *Flow
  input* shows and edits what a run asks for; ✎ and ✕ on each block. The card editor stays (*Cards*); both edit
  the same file. *Builder* in the edit bar opens `vaf_builder` in the
  inspector beside the flow: it sees the flow as it is in the editor and
  puts its answer straight into the blocks (unsaved).
- **Run record:** every flow run gets a Markdown document of what happened
  (inputs, each step with what went in and came out, agent instructions,
  tool calls with approvals, decisions with confidence, the person's
  answers, the result), written into the run's work folder when it ends.
  *Run record* in the result panel, `vaf flow record <run id>`. It names
  what it cannot show yet (file versions, system prompts, model digests,
  decision questions).
- *Arbeitszeugnis prüfen*: *Decision vorsortieren* lets the decision model
  grade first and the agent only the sentences below a confidence
  threshold (an input, default 0.8): in the test set as accurate as the
  agent alone with half the agent calls. It replaces the second opinion.
  *Testsatz messen* now shows the decision model's hits per confidence band
  and, with the agent, what each threshold would give.

### 2026-10-26
- *Arbeitszeugnis prüfen* grades sentence by sentence, in the new sub-flow
  *Arbeitszeugnis – prüfen (Sätze)*: the model labels each sentence's area,
  then grades one sentence per call with a whole grade 1-6 (the overall
  formula by rule); code names missing areas, groups and parts of the
  closing. The second opinion grades each sentence too and lists those to
  check. In the test set the agent hit 81 % (98 % within one grade), the
  decision model 65 % (94 %). `split_text` no longer ends a sentence at
  "1. April" or "z. B.".
- New tools `move_file` and `list_files`: file a document into a folder of
  the project (e.g. what a folder trigger brought in goes to
  `ablage/rechnungen`), copy, rename, and see which folders exist; never
  into `agents/`, `flows/` … or hidden folders, never overwriting.
- Arbeitszeugnis, Endzeugnis: the company description and personality
  traits stay in the present tense; redaction no longer sends the company
  section for the tense alone, and the form check does not count it as a
  mixed tense.
- `email_search` answers with ID and folder first on every line, lists a
  whole time span (limit 50 instead of 10), names the span it searched and
  puts what the request asks for (ToDos, what can be deleted) first. Its
  old answer format (date · sender · subject) won over the agent's rule, so
  Trico got no IDs for a next step.
- New agent `zeugnis_schreiber` for the writing steps of the Arbeitszeugnis
  flows (sentence to a target grade, section revised); the checks stay on
  `zeugnis_pruefer`. Both use the default model; give the writer a larger
  one if a fast model writes poorly.
- **Example packs:** a new project gets only the core (the agents for chat
  and Trico, and the flow *Build a flow*); the examples come as packs you tick in the new-project dialog
  or add later with `vaf examples add` (Mail, Arbeitszeugnis, Dokumente,
  Tabellen, Text, Entscheidungen, Ausflug, Code-Review). What a pack needs
  is found from the files. `vaf examples update` brings them up to date and
  keeps files you changed; see [getting started](getting-started.md#first-project)
  and [CLI](reference/cli.md).
- Mail via Trico: `email_manager` returns every mail with its ID and
  folder, `delegate_email` tells Trico to name mails by ID and folder in a
  next step (delete, move, answer) instead of by subject, and
  `email_manager` acts on given IDs without searching again. Before, a
  delete after a check went by subject and could hit the wrong mail.
- New template flow **Text korrigieren** with the agent `lektor` (no tools,
  no thinking): spelling, grammar and punctuation paragraph by paragraph,
  every change shown. *Arbeitszeugnis – redigieren* runs it as its last
  step instead of asking each section call to correct spelling as well:
  one job per call, smaller contexts, and it also catches the redaction's
  own mistakes. `merge_texts` takes `by` (as `split_text` cut the text)
  instead of a separator.

### 2026-10-16
- `think` goes to Ollama once (as its parameter, no longer also among the
  options); the texts the model gets at the tool limit and for a repeated
  call are quoted in [agents](concepts/agents.md).
- JSON answers (a task's `output_schema`): an agent without tools answers
  in one call with Ollama's `format`; an agent with tools gets, after its
  loop, one more message in the same conversation ("Now give the result as
  JSON …", see [tasks](concepts/tasks.md)). Before, a second call with a
  hidden prompt of its own made the JSON and never saw the model's answer
  (only the question, or the last tool result): the JSON came from a call
  without thinking that solved the task again. All Arbeitszeugnis tasks
  are affected; measurements before this date say little about the agent.
- A task with `output_format: json` and no `output_schema` now asks Ollama
  for `format: "json"`; it sent OpenAI's `{"type": "json_object"}`, which
  Ollama reads as a schema of an unknown type. Tasks with a schema send
  the schema, as before.

### 2026-10-13
- *Arbeitszeugnis prüfen* adjusts sentence by sentence: the new sub-flow
  **Arbeitszeugnis – anpassen** finds each graded sentence off the target
  grade by code (whole sentence from the text, lift or lower), one small
  call writes only the new sentence, `apply_text_edits` builds them in. The
  model copies no old wording, so nothing goes "not found"; sentences
  without an answer are named in the last review. The box *Vollständigen
  Entwurf erstellen* is gone (there is always a draft). Task
  `zeugnis_satz_anpassen` replaces `zeugnis_anpassen`.
- Test set, 65 guidebook sentences (motivation, expertise, behaviour,
  wishes): the agent (zeugnis_pruefer) 69 % hits / 95 % within one grade,
  the decision model 54 % / 88 %. The skills now name veiled praise as
  grade 5 ("durchaus", "nicht zu kritisieren", knowledge "zeigen") and have
  a ladder for wishes on their own.
- New tools `split_text` and `merge_texts` (a text into numbered
  paragraphs, lines or sentences, and back together); new template flow
  **Arbeitszeugnis – redigieren**: section by section, one small call per
  section with only its jobs, a word limit shared out by a short script.
  *Arbeitszeugnis prüfen* runs it as a sub-flow instead of one call for the
  whole text (whose thinking had filled gemma4:26b's context). Tasks
  `zeugnis_gliedern` and `zeugnis_abschnitt` replace `zeugnis_redigieren`.
- `zeugnis_leistung` no longer contradicts itself on "im Allgemeinen": its
  rule said 5, its table 4 (ver.di 4, other guidebooks 5); now 5, the
  cautious reading, and the table's grade-4 examples say "ausreichend".
  Found by the test set: gemma4:12b graded the example sentence 5.
- *Arbeitszeugnis prüfen* grades the overall formula by rule
  (`scripts/zeugnis_gesamtformel.py`: "stets", "vollste", restrictions)
  instead of trusting the model; the test set flow measures it as a third
  method and can be limited to areas. First measurement: decision model
  59 % hits / 91 % within one grade, overall formula 9 of 20; by rule 20 of 20.
- New template flow **Arbeitszeugnis – Testsatz messen**: grades
  sentences with a known grade (CSV `bereich;note;satz`) with the decision
  model and, optionally, the agent, and counts hits per method and area;
  see [the example](examples/arbeitszeugnis.md).
  New task `zeugnis_satz_bewerten`.
- Arbeitszeugnis skills, with the grade ladders of Püttjer & Schnierda:
  partial grades go by "one intensifier less = one grade lower" against
  the ladder of the area (motivation, ability under load, expertise,
  working style, quality), since many grade-2 phrases already contain a
  "sehr" ("sehr selbstständig"); new rows for behaviour towards customers
  and "kam stets gut zurecht". The burden-of-proof note moved to
  `zeugnis_form/references/recht.md`.
- `apply_text_edits` also finds a passage when a comma, semicolon or
  colon between two words differs (a model copying a sentence adds or
  drops one); the words must still match. In a round trip two of the
  adjusted sentences of *Arbeitszeugnis prüfen* were still the originals.
  An insertion after a sentence an edit replaced goes after the new
  wording. The flow's last review names graded sentences that are still
  in the draft but not at the target grade (the model left out their
  edit), so they can be fixed by hand. Missing parts (e.g. discretion)
  are only proposed as a gap `[…]`, never written out: the model had
  added a sentence praising a quality the reference did not mention.
- `zeugnis_form` is a short checklist (2.5k instead of 5.2k characters);
  the legal background moved to its file `references/recht.md`. With
  gemma4:26b the form check took 387 s of a 12-minute run, the other
  checks 30-50 s.
- Arbeitszeugnis skills: "stets vorbildlich" (behaviour) is grade 2, and
  where a wording has two readings the more cautious grade counts. The
  writing table wrote it for grade 2 while the grading table read it as
  1-2, so a reference adjusted to grade 2 came back with behaviour 1 on a
  second run (the second opinion marked it *unsicher*). Partial grades
  (engagement, expertise, results …) follow one rule in grading and
  writing: "stets" and an intensifier ("sehr", "äußerst") = 1, one of
  them = 2, none = 3. A Zwischenzeugnis's closing is graded on its own
  scale (no regret expected), and *Auf Endzeugnis umstellen* writes the
  closing anew in the target grade: before, the adjusted interim closing
  stayed and graded 3 in the Endzeugnis. The second opinion's questions
  know the interim closing and "stets/jederzeit sehr gut" (behaviour 1).
- `zeugnis_pruefer` no longer sets a temperature (was 0.2), so the model's
  default applies (gemma4: 1.0): with 0.2, gemma4:26b's thinking went in
  circles on the redaction until the context ran over; 0.8 already
  worked. Trico and `trip_planner` say `think: true` instead of `"low"`,
  which gemma4 does not know (it knows only on/off).
- Review steps: a form field of type `buttons` shows each option as a
  button that sends the form (no separate *Submit*); see
  [flows](concepts/flows.md#review-steps-hitl). *Arbeitszeugnis prüfen*
  asks with *Zeugnis anpassen* / *Fertig* instead of a choice plus
  *Submit*, and the draft at the end with *Entwurf übernehmen*.
- New tools `apply_text_edits` (build changes old → new and insertions
  into a text word for word, tolerant of PDF line breaks and quotation
  marks, report what is not found) and `compare_texts` (changed sentences,
  word counts, passages that must stay); see [tools](reference/tools.md).
  *Arbeitszeugnis prüfen* uses them instead of its own Python, which is
  down from about 100 lines to 40. `compare_texts` gives each passage that
  went missing its closest match and whether only word endings changed
  (a tense): the review warns only when more changed (gemma4:12b's
  Endzeugnis run had 9 warnings that were mostly the tense).
- *Arbeitszeugnis prüfen*: the review has a free-text field *Hinweise*,
  and *anpassen* brings sentences to a target grade 1-5 in either
  direction (for employees and employers): the task `zeugnis_anpassen`
  (was `zeugnis_verbessern`) marks per sentence whether it is lifted,
  lowered or left, from its grade, so the model no longer guesses the
  direction. That step loads one skill now, not four (`zeugnis_schreiben`
  has the phrases per grade; the agent loads only the skill a task names),
  so its context no longer overflows. Optionally (on by default) a
  script builds the changes into the reference word for word and shows
  the full draft in a text field to edit; what you take over is the
  result. The task returns the changes as data for that.
- *Arbeitszeugnis prüfen* can revise the whole draft: ticked in the review
  (to an Endzeugnis with the leaving date and reason, spelling and form,
  a word limit; anything else, e.g. tightening the company description,
  as free-text notes), the new skill
  `zeugnis_redaktion` rewrites it with the grading wordings protected; a
  script shows every changed sentence, counts words and warns when a
  grading wording changed.

### 2026-10-12
- *Arbeitszeugnis prüfen*: the script step only computes (overall grade,
  second opinion) and passes the findings on as data; the review shows
  them as tables, the rewrite task formats them with its own template.
  A flow result that is data (not a list of flat records) is shown like
  a review step shows it, as fields and tables, instead of JSON.
- Agents, tasks and flows may sit in sub-folders (`tasks/arbeitszeugnis/…`),
  skills in grouping folders: the file name stays the id, so references
  do not change when a file moves; selectors show *folder › name*. The
  template's Arbeitszeugnis parts are grouped this way. See
  [flows](concepts/flows.md#keeping-things-together-sub-folders).
- Arbeitszeugnis (German employment references) in the template, built
  for local models: six small skills (`arbeitszeugnis` and `zeugnis_*`,
  about 1,000-1,500 tokens each, loaded one per step), the agent
  `zeugnis_pruefer`, and the flow **Arbeitszeugnis prüfen**: four separate
  checks, a report with an overall grade, a review, and rewritten
  sentences at a target grade on request. Optional *Zweitmeinung*: a
  decision step (nimble) grades the key sentences with probabilities, and
  the report marks where it and the agent disagree. See
  [the example](examples/arbeitszeugnis.md).

### 2026-10-09
- The assistant writes flows: `vaf_builder` has the new built-in skill
  `flow_authoring` (design, step types, templates, reviews, triggers, and
  turning work done in a chat into a flow). **→ Flow editor** under its
  answer opens the flow in *Flows › Edit*, unsaved; an answer with a flow
  and the task it needs offers both files. A flow file in an answer is no
  longer offered as a skill. See [flows](concepts/flows.md#walkthrough).
- The README is shorter: what VAF is, key features, a comparison with
  other tools, use cases, install and first steps; the details live in
  these docs. The
  knowledge base's search measurement moved to
  [knowledge](concepts/knowledge.md#measuring-the-search).

### 2026-10-05
- `vaf bench --thinking-history` (or `--no-thinking-history`): measures
  agents with `include_thinking_history: true`, e.g. for qwen3; the report
  says which was used.
- The session history goes back to the model as it saw it: the tool calls
  of one round in one assistant message (they were split, one per
  message), so Ollama can take the previous turn from its cache instead of
  reading it again. `include_thinking_history: false` now leaves earlier
  thinking out of the history (the history from the database kept it).
- `vaf bench` lists every model call of a prompt (prompt tokens, prefill
  seconds, generated tokens), to see where Ollama's cache served a call;
  a memory number below what the model's weights take is marked (MTP
  models: Ollama reports the draft head).
- Trico keeps one knowledge tool, `knowledge_search`, for a quick fact;
  reading documents, comparing and summarizing go to `vaf_knowledge_analyzer`
  (`delegate_knowledge`). Three tool descriptions less in each of his calls.
- One context size for all agents: `num_ctx: default` is the new setting
  `VAF_DEFAULT_CONTEXT` (32768); every agent VAF ships and new agent files
  use it, reranking with the chat model too. Ollama reloads a model whose
  `num_ctx` changes, which cost seconds on every hand-over between agents
  (Trico 32k → vaf_knowledge_analyzer 64k and back; a rerank at 8k on every
  search). Your own agents: set `num_ctx: default` to spare the reloads.
- Trico's view has the same columns as the others: the chat beside the
  inspector, which shows his file. Before, his chat took the full width
  and a document he showed in the inspector pushed the page sideways.
- Trico has the built-in skill `vaf_help` (and `load_skill_resource` to
  read its pages): questions about VAF itself are answered from the
  installed version's documentation, as the release test plan expects.
- Chat input: Alt+Enter starts a new line too (like Shift+Enter; Enter
  sends); the input's tooltip says so.
- Document chips under an answer come only from what tools made or read
  and from the answer: a path in a skill's instructions (run_flows shows
  `invoice-2026-018.pdf` as an example) or in the model's thinking no
  longer gets a chip for a file that does not exist.
- The agent inspector shows what an agent fills before the first
  question (system prompt, skills, tools; tokens and share of `num_ctx`):
  an estimate while you edit, *Measure* counts with the agent's model.
  The tool picker shows each tool's estimated tokens. Text-processing
  agents of the template (`email_manager`, `data_extractor`,
  `document_designer`, `letter_writer`, `trip_planner`) and `vaf_builder`
  get `num_ctx: 32768` (16k was too tight for mails and documents).
  `vaf_image_analyzer` gets 16k (was 8k): enough for a PDF page as image, and
  below where gemma4:12b gets noticeably slower. A sub-session opened
  from the dashboard is no longer remembered as the Workbench's session.
- Dashboard › *Sessions* lists each session's sub-sessions under it (the
  sub-agent, its task, turns, last use; loop iterations of flows too), and
  opens them in the Workbench: what a sub-agent did is open to audit again.
  The search finds sessions by their sub-agents' names and tasks.
- No hidden Ollama options: VAF no longer adds `num_ctx: 16384` and
  `num_thread: 1` to agents that do not set them (one CPU thread slowed
  every layer that did not fit into the GPU). The shipped agents and new
  agent files name `num_ctx: 16384`; your own agents without it now get
  Ollama's default context, so add it there.
- Three general agents in new projects: `vaf_slim` (8 tools, the
  delegation skills, 16k context, for 8–16 GB), `vaf_default` (28
  tools, weather and delegation skills, 32k; before: every tool, 64k) and
  `vaf_max` (every tool and skill, 64k). `vaf bench --agent
  vaf_slim,vaf_default,vaf_max` runs each model as each of them.
- Every answer's telemetry names the model in its header and the Ollama
  options the turn ran with (`num_ctx`, `think`, …); the log line *Job …
  started* names model and context size. Which model a session used stays
  visible after the agent file changed (older turns: the model).
- `vaf bench [<model> …]`: measures models as agents on this computer
  (the template's default agent, two chat prompts with tool calls, a
  stand-in weather tool without network): load, prefill, generation,
  tools, total and context per prompt, whether the right cities were
  looked up and the answer is right, and what Ollama says about the
  model and its memory. Saved in `~/VisualAgentForge/bench/`.
- Model advice: the MTP variants `bvassie/gemma4:12b-it-qat-mtp` and
  `bvassie/gemma4:26b-a4b-it-qat-mtp` as alternatives (README, getting
  started, configuration, `.env.example`), with measured times.

### 2026-10-04
- `~/VisualAgentForge/.env.example`: every app setting with its default,
  grouped by topic (models, knowledge indexing, search, reranking, agents,
  server), with measured alternatives below; VAF writes it at each start.
  Copy a line into `.env` and remove the `#`.

### 2026-10-03
- Rerankings read the search's best 10 hits instead of 20
  (`VAF_RERANK_CANDIDATES`): half the time, nearly the same places
  (Qwen3-Reranker 0.6B on the Raumfahrt set: 44/68 on place 1 in 1.2 s
  instead of 45/68 in 2.5 s).
- A third way to rerank: a dedicated reranking model (`VAF_RERANKER_MODEL`,
  e.g. Qwen3-Reranker in Ollama), scored by the probability of its "yes";
  *Rerank: reranker* in the Knowledge view, `VAF_KNOWLEDGE_RERANK=reranker`
  for the agents, `vaf knowledge eval --reranker`. The eval now reports
  seconds per question for every reranking, and `--rerank-candidates`
  (`VAF_RERANK_CANDIDATES`) how many hits they read.
- The agents' `knowledge_search` can rerank its hits:
  `VAF_KNOWLEDGE_RERANK=model` (or `decision`; default `off`), also the
  Knowledge view's preset. A failing reranking model leaves the search's
  order.
- The knowledge search fuses its two sides differently by default: k 5
  and the keyword side counting half (before: k 60, even). More answers on
  place 1 in both test sets (Raumfahrt 36/68 instead of 33/68, Hybride
  Suche 6/8 instead of 5/8), keyword questions (codes, passwords) still
  first. `VAF_KNOWLEDGE_RRF_K=60` and `VAF_KNOWLEDGE_KEYWORD_WEIGHT=1`
  bring the old fusion back. No reindexing needed.
- The k of the knowledge search's rank fusion is a setting
  (`VAF_KNOWLEDGE_RRF_K`, default 60); `vaf knowledge eval --rrf-k
  10,20,30` measures smaller ones, also combined with `--keyword-weights`.
- The keyword side of the knowledge search can count less than the
  meaning side (`VAF_KNOWLEDGE_KEYWORD_WEIGHT`, default 1);
  `vaf knowledge eval --keyword-weights 0.75,0.5,0.25` measures other
  weights on your questions in one run. On the Raumfahrt set the meaning
  side alone put more answers on place 1 (37/68) than the even fusion
  (33/68).
- The test set `tests/data/raumfahrt/` now has seven Wikipedia articles
  loaded with the globe icon and 68 questions. Web pages: formulas are
  kept as their TeX (`\Delta v`) instead of one symbol per line, video
  thumbnails go.
- `vaf knowledge eval`: for an answer in no chunk, the closest passage now
  names its file, matches words at their start only ("eca" no longer in
  "became") and also uses the question's words, so it points to the
  right passage even when the document words the answer differently.
- Chunking: a block too large for one chunk (a long quote) no longer
  leaves the line after it ("— Carl Sagan") or before it as a chunk of a
  few tokens; its pieces fill chunks with their neighbours. The next
  **Update index** takes the files again.
- A [release test plan](plans/release_test_plan.md): the whole product
  along the ways a user takes (install, the README walkthrough, template
  flows, safety, failures, long runs), written for testers new to VAF.
- Chunk overlap is off again (`VAF_DEFAULT_CHUNK_OVERLAP_TOKENS=0`):
  measured on the Raumfahrt set it made 23 % more chunks and the search
  worse (top 5: 26 → 23 of 28). The next **Update index** takes the files
  cut with overlap again.
- Every indexed file records how it was cut (chunk setting, cleanup): after
  a change of the setting or an update of VAF's cleanup the files show as
  *changed* and the next **Update index** takes them again, no rebuild
  needed (the first update after this one takes all files once).
  `vaf knowledge eval` names the setting the index was made with and warns
  when it is not the current one.
- Web pages into the knowledge base: the globe icon in the Knowledge view
  (or `vaf knowledge add <url>`) keeps a page as Markdown with its
  headings in `knowledge/web/` and indexes it; Wikipedia articles come
  from Wikipedia's API with tables and infobox, without footnotes and
  link URLs. Fixed: adding a work file to the knowledge base (chat, file
  browser) failed to start the indexing.
- Knowledge chunks overlap: where a chunk ends only because it is full,
  the next one starts with its last sentences (up to 80 tokens), so a fact
  cut off from the paragraph before keeps its context, above all in
  documents without headings. **Rebuild** once; `vaf knowledge eval` shows
  the overlap in its setup line.
- `vaf knowledge eval` finds an answer through Markdown links and lost
  spaces (`5 kg Hydrazin` in `5 kg [Hydrazin](https://… "Hydrazin")`), so
  questions on web pages saved as Markdown count. Links with a title in
  converted documents (HTML, Office) now become their text too; **Rebuild**
  once to clean them.
- Markdown files go into the knowledge index without link URLs and images
  (their text and descriptions stay), like PDFs and Office files; the
  files themselves stay as they are. **Rebuild** once. A second test set,
  `tests/data/raumfahrt/` (three Wikipedia articles, 28 questions, German,
  English and cross-lingual).
- `vaf knowledge eval --file …` takes a questions file from anywhere (e.g.
  the test set `tests/data/hybride_suche/`); its runs are compared only
  with runs of the same file. Measured: reranking by System One was slower
  than by the chat model, with the same top hit.
- Experiment: rerank with System One. The Knowledge search offers *Rerank:
  decision* next to *Rerank: model* (a yes/no question per candidate, sorted
  by the probability of yes); `vaf knowledge eval --rerank-decision`
  measures it.
- `vaf setup` shows the Ollama version and what decision steps need: a
  warning for a server older than v0.35, the decision model as optional
  (`--with-decisions` pulls it).
- Decision docs: no promise of speed any more. Measured: with a fast chat
  model an agent step that writes the same answer as JSON is about as
  quick; what a decision adds is how sure it is.
- New example flow *Compare decision and agent* (`compare_decision_agent`):
  the same message sorted by a decision step and by an agent step, both
  answers side by side, durations on the step cards.
- Decision answers: `yes_no` has a `confidence` too, computed like System
  One's for the other kinds, so a threshold means the same for all three
  (59 % yes → 0.02).
- Decision answers: `choice` also has `probability` (the chosen option's
  own probability, next to the stricter `confidence`); a `score`'s
  probabilities are named by level (`annoyed: 0.93`), not numbered.
- New example flow *Triage a message* (`triage_message`): a decision step
  sorts a message (team, urgent, mood) and routes it when sure, asks you
  when not. Decision criteria `yes:` / `no:` work as written in YAML.
- The manual test plan (checks with a real Ollama for the latest changes)
  is now in the docs: [test plan](plans/test_plan.md).
- Decision steps (experimental): `type: decision` answers questions about a
  state with probabilities through Ollama's System One endpoint (Ollama
  v0.35+, a System One model, `VAF_DECISION_MODEL`): `choice`, `yes_no`,
  `score`; a condition routes on the answer and on how sure it is. Editor
  card with a questions editor. The `ollama` package is now 0.6.3.

### 2026-10-02
- `vaf knowledge eval` measures the knowledge search with questions whose
  answer you know (`knowledge_eval.yaml`, `--init` writes an example):
  where the right chunk lands in the search, on the meaning and keyword
  side and after reranking (`--rerank`), with top 1 / top 5 / MRR, compared
  with the previous run.
- Knowledge chunks are smaller by default: about 260 tokens, at most 320
  (was 400/500), so a fact is found by meaning too, not only by keywords.
  Existing indexes keep their chunks until a **Rebuild**. The example flow
  *Summarize a document* reads 18 chunks per part (was 12).
- Knowledge search: the full-text side searches substrings, so a word of
  the question also finds the compounds ending in it ("Proben" →
  "Bodenproben"); words under three letters ("kg") are no longer searched
  as keywords. The new table is filled from the existing index when the
  project is opened (no rebuild). Questions are embedded with the search
  instruction of Qwen3-Embedding (and mxbai/snowflake models).
- Trigger editor: in *Edit* mode a **Triggers** section adds and edits a
  flow's triggers as cards (fields per kind, cron presets, flow / tool /
  knowledge-folder pickers, a preview like "Mon–Fri at 08:00", problems on
  the card). After saving, the run view's Triggers panel shows the new
  triggers right away.
- Knowledge search: a chunk with a rare word of the question ("Bodenproben")
  is no longer pushed out by chunks that only share common words with it
  ("wurden", "Erde"); weak full-text hits no longer count in the ranking.
  Rerank reads the part of a long chunk with the question's words instead
  of only its start. No rebuild needed.

### 2026-10-01
- Roadmap D5 *Chat commands*: the planned commands with their order
  (`/flow`, `/new`, `/search`, `/reindex`/`/rebuild`, `/remember`/`/memory`,
  `/tool`, `/help` first).
- Knowledge triggers: `knowledge: contracts` in a flow's `triggers:` starts
  it for every new or changed document of that knowledge folder once it is
  indexed (a rebuild of the index starts nothing). Chat commands (`/flow`
  first) are now their own item in the roadmap.
- Flow events: `after: write_invoice` in a flow's `triggers:` starts it
  when a run of that flow ends (`status: completed/failed/…`), with its
  output and error as inputs; `after: "*"` with `status: failed` is an
  error flow for the project. Runs from `vaf` count too; chains cannot
  loop.
- Webhook triggers: `webhook: true` in a flow's `triggers:` gives it a
  secret URL; each call starts a run with inputs from the request (body,
  query, headers), optionally checked by an HMAC signature, repeats
  dropped with `once_per`. `VAF_PUBLIC_URL` for tunnels and reverse
  proxies.
- Watch triggers: `watch:` in a flow's `triggers:` calls a read-only tool
  every so often and starts the flow when a condition becomes true, a new
  item appears or the result changed (stock levels, web pages, feeds,
  table rows). Tools now say whether they are read-only (tool reference).
  A faulty trigger no longer blocks the flow's other runs.
- Mail triggers: `mail: VAF/Invoices` in a flow's `triggers:` starts a run
  for every new mail in that folder (optionally narrowed by an IMAP
  `search`): sender, subject, text and attachments as inputs, the
  attachments in the run's work folder; `move_to`/`mark_read` once the
  run started. Moving a mail into the folder is the command.

### 2026-09-30
- Folder triggers: `folder: inbox/scans` in a flow's `triggers:` starts a
  run for every new file dropped there, with the file (copied, or moved
  with `move: true`) in the run's work folder as input `file`; one run
  after the other, only files that stopped changing.
- Flow triggers: `triggers:` in a flow file starts it on a schedule (cron)
  or every N minutes/hours/days while VAF runs. Each trigger is off until
  switched on in the new *Triggers* section of the run view (or with
  `vaf triggers on`); ⚡ *Fire now* tests it; missed times are caught up
  (`catch_up`); the dashboard lists the next times under *Scheduled*.
- Roadmap: several Ollama servers (D4): VAF spreads turns over the
  servers of your network by model, loaded models and load; planned.
- At most `VAF_MAX_PARALLEL_JOBS` (4) agent turns run at once; the next
  ones wait in order, say so in the chat (*Waiting for a free place*) and
  show as *queued* on the dashboard. Long turns get a thread pool of their
  own, so they no longer slow the UI down.
- Sub-agents run on the server's event loop: *Stop* on the calling turn
  stops them too (before, the caller waited for the sub-agent's end), and
  their steps stream without delay.
- Triggers roadmap: runtime decisions (one server process, a fire key in
  the DB against double runs, APScheduler 3 for schedules) and phase 0,
  the review of threads and the event loop.
- Roadmap for flow triggers ([triggers roadmap](plans/triggers_roadmap.md)):
  schedule, folder, mail, a generic `watch` trigger (a read-only tool plus
  a condition), webhooks, flow events; planned, not built yet.

### 2026-09-29
- Add to the knowledge base from the chat (book icon on an attached file)
  and from the file browser: a copy in `knowledge/`, indexed in the
  background; the chat reads the attached file directly meanwhile
  (`POST /api/v1/knowledge/add-work-file`).
- File browser in the inspector: work files (per session) and knowledge,
  with preview (PDF, images, Markdown, text, CSV as a table), download,
  upload, new folder, delete. Opened from the chat's folder icon and
  *Files of this run* in a flow's result; `GET /api/v1/files/list/{area}`.
- Experimental reranking in the Knowledge search: the *Rerank* switch lets
  the chat model (`VAF_RERANK_MODEL`) score the best 20 hits and reorder
  them, showing each hit's score, its place before and the time taken.
- Multilingual knowledge: indexing notes each file's language (py3langid,
  97 languages, offline); hits name it, and with several languages
  `knowledge_search` says so and takes the question in each of them
  (`alternatives`), searched together and combined by rank.
- Cleaner knowledge index: links become their text, footnote marks and
  markup go; in PDFs running headers and footers go and bold lines become
  headings (a Wikipedia PDF: 2 → 25 sections, no more header/footer
  chunks at the top of every search). Agents are told to search in the
  documents' language. **Rebuild** the index once to clean older entries.
- Sources in the chat: under an answer that used the knowledge base, a
  chip per file it read; a click shows the file's chunks in the inspector
  with the one read marked. A sub-agent's reading counts too:
  `run_sub_agent` ends its answer with the knowledge it used, so Trico's
  answers show the sources `vaf_knowledge_analyzer` read.
- Knowledge indexes presentations (.pptx, .odp), spreadsheets (.xlsx,
  .xls, .ods, .csv), web pages (.html, .htm) and e-books (.epub) too,
  Microsoft Office with markitdown, OpenDocument with odfpy: slides with
  their number and speaker notes, every sheet under its name as a table.
- Trico starts flows: new tools `list_flows`, `start_flow` (with your
  approval) and `get_flow_run`, and the built-in skill `run_flows`. The run
  works in the background; when it stops, Trico's chat gets a note that
  his next turn receives as system information (shown as an info line).
- A document opened from a flow result's thumbnails: ✕ goes back to the
  result instead of closing the inspector.
- A flow run's *Documents* come from all its steps, also those inside
  branches and loops: a PDF shows even when the run's result is something
  else (the mail that sent it, or no result).
- A flow run's *Documents* come from all its steps, also those inside
  branches and loops: a PDF shows even when the run's result is something
  else (the mail that sent it, or no result).
- Flow results: a branch's result is its last step that produced one, so
  *Write an invoice* with *create* shows the PDF instead of `null` (the
  skipped mail step no longer blanks it out). Switching to another flow
  starts with *New session per run* again instead of keeping the session
  of the run you had open.
- Calmer UI while a model runs: the chat draws a streaming job at most
  five times a second and no longer redraws the history for every chunk;
  a step you open (e.g. a tool call) stays open, and the feed only follows
  the stream while you are at its bottom. A busy machine no longer
  reloads the page (the browser may be away 15 s). In the flow editor a
  renamed step keeps its card open and TAB / ENTER keep the cursor.
- English first: the example flows, the Typst templates and their
  examples, and the sample contact list default to English; German stays
  one choice away (*Language* `de`, `"lang": "de"`).
- The project README has one quickstart per system (macOS / Linux,
  Windows), a guided first run (project, Trico, an invoice, knowledge, a
  flow, your own agent, mail) and tips on models and `.env` secrets;
  architecture and CLI details live in these docs.
- Built-in agents: `trico` and `vaf_builder` ship with VAF (like the
  built-in skills) and update with it; saving one in the inspector makes
  a project copy, ↺ resets it. Existing projects' own files count as
  copies: reset them to get the current Trico. The inspector has no *Own
  session* field any more (`session:` stays in the file).
- No sub-agent without a skill: `run_sub_agent` runs only agents a skill of
  the caller names (`agents:` in the skill's frontmatter; the error lists
  the covered ones), and `agent` is required. New template skills
  `delegate_email`, `delegate_documents`, `delegate_images`,
  `delegate_history`, `delegate_knowledge`, `delegate_general`; Trico and
  `vaf_knowledge_analyzer` use them, `tabular_file_operations` names its
  worker agent. Your own delegating agents need such a skill now.
- Tools give flows data, models text: in a flow's tool step
  `imap_read_emails`, `imap_list_folders`, `imap_download_attachments`,
  `websearch`, `render_typst`, `analyze_tabular_file`,
  `search_tabular_file_rows`, `knowledge_search`, `geocode_search`,
  `route_planner`, `get_current_datetime` and `download_file` return data
  (e.g. `{emails: [...]}`), in a chat the text as before. The tool
  reference shows *Data in flows* per tool. *Weekend trip* takes its dates
  from `get_current_datetime` (`saturday`, `sunday`) instead of a script.
- Example flows without code: *Write an invoice*, *Personal serial
  letters* and *Sort the inbox* have no Python left (others at most ~10
  lines). What made it possible: tools give flows data (below), review
  steps show data as tables, the Typst templates take text lines or table
  rows and compute dates, Jinja filters for the glue (see
  [flows](concepts/flows.md#templates)). New agent `data_extractor` and task
  `invoice_items` (free item lines to data); `personal_letter` also returns
  the recipient's name. Your details are flow input defaults now, not code.
- New example flow *Personal serial letters* (`serial_letters`): contacts
  from a CSV or Excel file (German column names work too), agent
  `letter_writer` with the task `personal_letter` writes each text from one
  contact's record, you check all drafts at once, then a PDF per letter
  (template `letter`) and optionally a mail with it. Example list:
  `knowledge/examples/contacts.csv`.
- Document preview in the inspector: chips under a chat answer and
  thumbnails in a flow's result open PDFs (page by page), PNGs and SVGs the
  agent or flow created, with download. New endpoint
  `GET /api/v1/files/preview/...`.
- New example flow *Write an invoice* (`write_invoice`): item lines in, PDF
  out, without a model (script, `render_typst` tool step with the
  template `invoice`); with an address, a review and then the mail with
  the PDF attached.
- New tool `render_typst`: documents as PDF, SVG or PNG with Typst, from a
  template filled with JSON or from Typst markup. New template skill
  `typst_documents` (templates `invoice`, `cv`, `letter`, `chart` with
  examples, a Typst cheat sheet, own fonts and `@local` packages in its
  folder) and agent `document_designer`. See [tools](concepts/tools.md#documents-with-typst).
- New example flow *Sort the inbox* (`sort_inbox`): the folders the server
  has (tool step), `email_manager` suggests where each mail goes (task
  `sort_suggestions`, now with sender and subject per mail), you check a
  table and can leave mails out, then loops of tool steps create missing
  folders and move the mails. Nothing is deleted.
- New example flow *Answer an email* (`answer_email`): `email_manager`
  drafts a reply (task `draft_reply`, now taking an ID or a search), you
  edit it in a review step, then tool steps send it (`approve: true`) and
  mark the email as answered. The flow check now evaluates conditional
  approvals when the arguments are written into the step (no warning for
  `imap_set_flags` with `\Answered`, an error for `\Deleted`).
- Windows: Python scripts of flows talk UTF-8 through their pipes. A
  result with an emoji failed (`UnicodeEncodeError: 'charmap' codec`),
  umlauts in printed output came out garbled.
- New template agent `email_manager` (replaces `email_analyzer`): a short
  prompt, the mail tools and four skills it loads per job (`email_search`,
  `email_triage`, `email_replies`, `email_attachments`), plus the tasks
  `inbox_digest`, `draft_reply` and `sort_suggestions`. New projects get
  them; for an existing one copy the files from
  `src/visual_agent_forge/templates/project_template/`.
- Skills are unloaded in long conversations: instructions loaded more than
  one turn ago are left out of the model's context with a note to load the
  skill again (before, a cut-off part of them stayed).
- The template skill `open_meteo_weather` now also lives in the folder of
  that name (was `skills/meteo_weather_forecast/`); a test keeps name and
  folder of template skills the same.

### 2026-09-28
- Tools say whether they are for flows: skill loading and `run_sub_agent`
  help a model think and are not for tool steps (the check reports them,
  the editor does not offer them, the step refuses them); the session
  history tools give a warning. The tool reference shows it under **Flows**.
- Knowledge tools trimmed to five with one purpose each:
  `knowledge_fetch_chunk` is gone (`knowledge_fetch_context_window` with
  `before: 0, after: 0` reads a chunk alone); the context window is for the
  text around a search hit, `knowledge_fetch_chunks` for a section or
  reading window from `knowledge_file_outline`. Agent files that list
  `knowledge_fetch_chunk` should drop it.
- Reading documents part by part: `knowledge_file_outline` plans reading
  portions with `max_chunks` (`windows`: small sections grouped, long ones
  split), the new tool `knowledge_fetch_chunks` reads one in a call. New
  example flow *Summarize a document* (tool steps plan and read, an agent
  summarizes each part, one writes the overview) with the agent
  `text_summarizer` and the tasks `summarize_section`, `combine_summaries`.
- Flows: **tool steps** (`type: tool`): one tool call without a model, the
  inputs are its arguments, through the same checks, context and log as an
  agent's call; its result is data when the tool returns data (a dict or
  list, or JSON), otherwise its text. Tools that need approval run only
  with `approve: true` (put a review step before). A tool may now return a
  dict or list: the model sees it as JSON.
- New tool `knowledge_file_outline`: the sections of an indexed knowledge
  file with the chunk range of each, to read a long document part by part;
  `knowledge_fetch_context_window` takes up to 10 neighbours. New example
  agents `vaf_knowledge_analyzer` and `email_analyzer`.
- API: all file system work is in the file API (`/api/v1/files`), the
  other APIs are JSON only. Knowledge files and folders moved there from
  `/api/v1/knowledge/files|folders` (new: `/api/v1/files/folders/{knowledge|workbench}`);
  deleting a knowledge file through the file API now also takes it out of
  the search index (it used to leave its chunks behind).
- **Session manager** in the dashboard (*Sessions*): all sessions with
  turns, files, last use and first message; search and filter (kind,
  unused for N days), open, **archive** (kept whole, out of the session
  selectors) or delete them, one by one or several at once. The session
  selectors list no sub-sessions (`…/sub_…`, `…/items_0`) any more.
- **Trico** has his own entry at the top of the sidebar: a calm chat with
  only him in his session, no agent or session selectors (in the
  Workbench it was easy to go on in his session with another agent). It
  shows when the project has the agent `trico`.
- Test runs start from a defined point: in the *Agents* view every message
  clears the agent's test session first, in the *Tasks* view every run
  (follow-up questions continue it). Attached files stay.
- Trico's prompt reworked: one fact per memory key with clear names
  (`family_son_bruno_age`), all of them stored in the turn they come up
  and read in one call at the start; heavy work (inbox, documents,
  research, long history) goes to a named sub-agent (`vaf_default`,
  `vaf_session_summarizer`, `vaf_image_analyzer`); only the tools he was given.
  Temperature 1.0 (gemma4's recommendation).

### 2026-09-25
- `memory_retrieve_fact` reads several keys in one call (a list, up to
  20): an agent picks what matters from `memory_list_keys` and reads it at
  once, whether the facts are stored in one key or in many small ones.
  Trico reads his memory this way at the start of a conversation.
- The Workbench remembers the agent too, not only the session: back from
  the dashboard or the logs, Trico is still Trico. A session without
  messages yet (Trico's before the first one, a new one) no longer jumps
  to another session when you come back.
- New example flow *Weekend trip planner* (`weekend_trip`) with its agent
  `trip_planner` and the tasks `check_destination` and `day_plan`: route and
  weather per destination in a loop, a ranking script in `scripts/`, a
  review step, a condition, no API keys. It replaces the two quick research
  examples (`example_flow`, `example_flow_loop`); *Research with review*
  stays.
- Script steps on Windows keep the backslashes of a path in the command
  (`C:\Tools\convert.exe` became `C:Toolsconvert.exe`). The tests run on
  Linux, macOS and Windows with every push (GitHub Actions), which found:
  on macOS, Pythons built without SQLite extensions (python.org, Apple)
  had no knowledge search; VAF uses `sqlean.py` there. On Windows, API
  answers carried `\` in file paths, a knowledge folder `/docs` was not
  found, and a changed CSV cell turned the file's line endings into `\r\n`.
- Deleting a session no longer takes along sessions whose name merely
  starts the same (deleting `s1` also deleted `s10`), and no longer stops at
  the first locked file (Windows: open in another program): the other files
  go, the locked ones are named. The dialog said the work folder stays; it
  is deleted.
- Windows: script steps also work with `VAF_ENV=development` (they no
  longer depend on the event loop uvicorn picks there); a timeout or Stop
  ends a script's whole process tree (`taskkill /T`). A second start on the
  same port stops with "port in use" instead of starting again (Windows let
  two servers share the port); the start prints the address VAF listens on.
- Knowledge: `.odt` files (LibreOffice) are indexed, with headings, lists
  and tables. Old `.doc` files are not (save them as .docx).
- `VAF_DEFAULT_VISION_MODEL` falls back to `VAF_DEFAULT_MODEL` when unset
  (it had its own fixed default, so setting only the chat model left the
  image analyzer on a model that might not be installed). The first start
  saves a vision model only if it differs from the chat model.
- Model setup mistakes are explained: the first start labels the installed
  models (chat, tools, vision, embeddings) and asks again when a model
  cannot do its job; a job failing with 401 says to run `ollama signin`,
  "does not support chat" that the agent needs a chat model.
- The first start asks which models to use (chat, vision, embeddings): the
  models already in Ollama are listed, VAF's defaults only suggested, cloud
  models allowed on request; saved in `~/VisualAgentForge/.env`. `vaf setup
  --models` asks again.

### 2026-09-24
- Windows: the check whether a job's process still runs no longer uses
  `os.kill(pid, 0)`, which sends Ctrl+C there; the example flow gets its
  date from Python (`date` is no program on Windows).
- Trico thinks a little (`think: "low"`) and has a personality (warm,
  curious, a light touch of humour). He is livelier on `gemma4:26b`: pull
  it and set it as his model; he starts on the default model.
- Workbench: type a name into *Session Context* to open that session or
  start a new one (e.g. `trico`); session ids were only generated before.
- Trico answers without thinking (`think: false`) and with a shorter,
  decisive prompt: telling him your name and asking for the weather made
  the model plan its two tool calls in circles.
- An agent can have its own conversation: `session: trico` in its file (or
  *Own session* in the inspector) makes the Workbench open that session
  when the agent is picked. Trico has one.
- Memory is kept for the project: a fact an agent stores (the user's name,
  a preference) is known in every later conversation, shared or private
  to the agent, and survives deleting a session. New tool
  `memory_delete_fact`. Trico now gets to know the user (name, work,
  interests, preferred answers) and remembers it.
- New example agents: `trico`, a conversation partner who searches the
  session history, reads turns in full and keeps facts in memory, and
  `vaf_session_summarizer`, which he calls for summaries of longer stretches.
  The session history tools of a sub-agent read its caller's conversation.
- Long sessions: the model gets the last 5 turns (`VAF_HISTORY_TURNS`, was
  10), only the newest with its full tool results, and a note when the
  session is longer. New tools `session_history_search` (by words, turn
  numbers or date; each turn compressed) and `session_history_read` (a turn
  in full) let the agent look older turns up. See [agents](concepts/agents.md).
- README: Open WebUI in the comparison: the better app for chatting with
  your models, VAF for putting them to work.
- Licence: VAF is now under the GNU AGPL v3.0 or later (was MIT), like the
  PyMuPDF library it uses for PDFs. The sidebar's version links to the
  source code.
- VAF listens on this computer only by default: 127.0.0.1 and ::1 (IPv4
  and IPv6). Before, it listened on every network interface, and the UI has
  no login. `VAF_HOST` opens it to the network on purpose, with a warning
  at start. See [configuration](reference/configuration.md).
- Knowledge view: during a **Rebuild** the files it has not reached yet
  show "queued" instead of staying green, and turn green one by one.
- Reviewed the files untouched so far: chat attachments are named by the
  file name the server stored (a file uploaded twice is listed once); the
  upload response no longer contains the server's absolute path; a failing
  UI event listener no longer keeps the others from the event. New
  projects: `summarize_task` no longer asks for a "hello world statement";
  the example flow's Python step counts words and sources of the research.
- Script steps (reviewed, `flows/script_runner.py`): `print()` in a
  function no longer turns its result into text; errors name the line and
  show the script's last output; a timeout or a cancelled run also stops
  the processes a script started; commands never read the server's
  terminal; `execution_mode: python` never falls back to a program on the
  PATH; a command may carry arguments (`pandoc --version`); an input can
  no longer replace `PATH`. Scripts get the project's `.env`, not VAF's own
  environment. See [flows](concepts/flows.md#scripts-script).
- Knowledge: PDFs are converted with pymupdf4llm: headings (a book's
  chunks now carry their chapter) and ruled tables survive; markitdown
  found neither. Word files are indexed again: markitdown's Word support
  was not installed, so every .docx failed. Vectors use the whole int8
  range (scaled per vector, cosine distance); with the fixed scale before,
  a test found only 76% of the 10 nearest chunks, now 99%. The index
  records its embeddings model, so changing it (e.g. to the much faster
  `qwen3-embedding:0.6b`) takes one *Rebuild* instead of mixing vectors.
  **Rebuild the index once after updating.** The log shows per file how
  long converting and embedding took. See [knowledge](concepts/knowledge.md).
- `analyze_pdf_file` returns pages as Markdown too (headings, tables as
  Markdown tables: an invoice's line items stay rows), with PyMuPDF
  instead of pypdf. `VAF_DEFAULT_EMBEDDINGS_DIM` is gone: the vector size
  comes from the embeddings model.
- README brought up to date (sub-flows, tool budget, offline knowledge
  indexing, dashboard; the roadmap outlook). The sidebar, the API docs and
  the dashboard now all show the installed package version (the sidebar
  said v1.0.0, the API 0.0.1).
- Flows: new step type `flow` runs another flow of the project as one step
  (its declared inputs mapped like a task's variables, its output as the
  result); a loop with `flow_ref` runs a flow per item (before, it silently
  returned `[]`). Loops take `on_error: continue | collect` to go on after a
  failed iteration. See [flows](concepts/flows.md).
- Startup opens no project database any more: the server cleans up what a
  stop left "running" (jobs, turns, flow runs) in a project when it first
  opens it. Jobs and flow runs record the process that runs them, so the
  runs of a `vaf` CLI process (e.g. from cron) are never marked as ended
  while they go on, and the run view shows them as running.
- `VAF_ACCESS_LOG=true` shows one console line per HTTP request again
  (off by default); requests with a wrong or missing API key are always
  logged as warnings, without the key. A missing key is now a 401 like a
  wrong one (it was a 422). See [configuration](reference/configuration.md).
- Log: jobs (start, end), every tool call, flow run starts and indexing
  runs (start, each file, summary) are logged at level Info; before, the
  log showed hardly more than the server start. Also: review answers
  (yes/no only), pause/resume/restart/cancel of flow runs, saved and
  deleted definitions and knowledge files, deleted sessions, Ollama
  coming and going, model pulls; refused tool accesses as warnings. No
  content in the log, and no line per HTTP request any more. Fixed on the
  way: `vaf knowledge reindex` failed since the knowledge review; session
  functions logged to a logger that never reached the log file.
- Tool limits: `max_tool_turns` now counts the rounds with tool calls (it
  counted the answer too, so `max_tool_turns: 1` allowed no tool at all,
  and an agent file without the field got 1 instead of the default 10).
  When an agent wants more tools than allowed, the chat shows *Tool limit
  reached* and the agent answers with what it has (never a blank answer);
  a tool call repeated right after itself is not run again, and a model
  stuck repeating it is made to answer. See [agents](concepts/agents.md).
  The answer after the limit is given without thinking (qwen3 used it to
  plan the next tool call instead of answering) and with a clearer
  instruction to answer with what the agent has.
- Chat: the live view of a running job is the same component as in the
  flow run view (no visible change); after switching the project no stray
  "Ollama" warning from the previous page any more.
- Knowledge: nested lists were indexed twice, HTML blocks and quotes not
  at all, and headings with brackets ("Results (2024)") were not used as
  headings; large tables are split with their header row in every piece;
  indexing needs no network any more (chunk sizes are estimated from the
  text length instead of a tokenizer downloaded from Hugging Face; the
  `tokenizers` and `huggingface-hub` dependencies are gone; the log shows
  the model's real tokens per chunk after each run) and embeds a file's
  chunks in batches instead of one call per chunk. Re-index (*Rebuild*)
  to apply this to indexed files.
- Launcher: listens on the port of `VAF_API_URL`; with `VAF_ENV=development`
  it reloads only on changes to VAF's code (it watched the folder VAF was
  started from, so saving a flow script could restart the server).

### 2026-09-24 (continued)

- Review of the REST API and its clients: the files API keeps every path
  inside its folder (`agents/../.env` was accepted, as anything inside the
  project); pausing a flow run needs the project's key, and a run or a
  waiting tool approval can only be seen and decided with the key of its
  own project; a sub-agent's workbench files are its caller's session
  folder, as for its tools. Removed: `GET /sessions/<id>/jobs` (use
  `GET /jobs?session_id=`) and `GET /skills/<name>` (use
  `GET /skills/<name>/file`).
- Memory tools: a sub-agent now reads and writes the facts of the session
  that called it (it used to have an empty memory of its own), like it
  already shares the caller's files. See [tools](concepts/tools.md).
- Review of the project management: creating a project can no longer
  wipe the list of projects (`projects.json` is written atomically, and an
  unreadable one is reported instead of being reset); a failed creation
  removes its half-made folder, so the name can be used again. The unused
  `templates/dev_templates` folder is gone.
- Review of the agent, task and skill loaders: agents in sub-folders of
  `agents/` are no longer offered (they could never run, like tasks in
  sub-folders); the whole text below an agent's frontmatter is its system
  prompt (a line `---user---` used to cut off the rest unnoticed); a broken
  frontmatter names the file and the problem. `GET /api/v1/agents/<id>`
  works again (404 for unknown agents).
- Review of the job worker (chat, task and flow-step jobs): a failed job's
  error appears once in the log instead of twice; the jobs API
  (`/api/v1/jobs`) has typed responses. Nothing changes in how jobs run or
  stop.
- Agents and Tasks views: **Include agent file** / **Include task file** in
  the input bar sends the file as the inspector shows it to the builder,
  like *Include SKILL.md* in Skills. All three boxes show in Edit only.
  The Tasks view's chat now ends where it does in the other views; its
  form takes its room from the messages.
- Dashboard: an icon left of the project selector (with the waiting badge)
  instead of a sidebar entry, and a **Log** view (Activity | Log): the
  newest entries of `~/VisualAgentForge/log/vaf.log` with level, filter
  and follow. The log file is now actually written (the file handler was
  never added before). Starting VAF opens the view used last, the
  Workbench at first, never the dashboard.
- Sidebar as a way in, step by step: Dashboard on top, then **Forge the
  Agents** (Workbench, Agents, Tasks), **Temper the Engine** (Skills,
  Knowledge), **Unleash the Crew** (Flows). The very first start opens
  the Workbench. (Changed 2026-10-30, see above.)
- Agents, Tasks and Skills views: **Run / Edit** on the left like in Flows.
  Run uses the thing (run a task, try an agent or skill); Edit talks to a
  *Builder* (`vaf_builder` unless chosen otherwise) that writes it; in
  Tasks, Edit hides the form. Replaces ✎ and the Agents view's *Chat with*.
- One builder agent `vaf_builder` (default model; preloads the agent, task
  and skill authoring skills and `vaf_help`) replaces `skill_builder` in
  new projects; it is created on first use. Skills view: the default
  agent; Agents and Tasks views: **✎** switches the chat to it and back
  (▶ still runs a task with the chosen agent). Existing `skill_builder`
  files stay as ordinary agents.
- Skills view: an *Agent* selector like in the Tasks view (default
  `skill_builder`). The template skill `open_meteo_weather` names the real
  tools `geocode_search` and `get_current_datetime` (projects created before
  keep the old names; the skill inspector points them out). After a reload
  the view's inspector opens again.
- **Agents view** like Tasks and Skills: *Agent* (edited in the inspector)
  and *Chat with* (the agent itself to try it, or e.g. `vaf_default` to
  write it); **→ Agent inspector** takes an agent file from any chat
  answer; new built-in skill `agent_authoring`. See [agents](concepts/agents.md).
- Tasks view: **→ Task inspector** under chat answers takes a task file
  into the task inspector (new built-in skill `task_authoring` writes one,
  output schema included); after saving, the view switches to the new task.
  The run button is an icon like the chat's stop button.
- **Tasks view**: choose a task and an agent, fill in the inputs, *Run*
  runs it like a flow step (answer format enforced), one session per task,
  the task file in the inspector. Sidebar in two groups: Dashboard,
  Workbench, Flows | Agents, Tasks,
  Skills, Knowledge. See [tasks](concepts/tasks.md).
- Tools accept object and list parameters sent as JSON strings (e.g. by
  qwen: `"params": "{…}"` for `generic_api_request`), in every tool.
- Workbench: 📋 loads a **task as prompt** (choose, fill in its inputs, the
  rendered prompt lands in the input field; `GET /api/v1/tasks`,
  `POST /api/v1/tasks/{id}/prompt`). The input field is multi-line (Enter
  sends, Shift+Enter new line). After a reload VAF opens the view used last.
- Agents: **Preload skills** (`preload_skills: true`) puts the instructions
  of the agent's skills into its system prompt; the skill list is appended
  to prompts without `{{ formatted_skills }}` (before, such agents did not
  learn about their skills). `skill_builder` preloads its skills.
- **Skills view**: write skills with the assistant `skill_builder` (created
  in the project on first use; its own session per skill), take a SKILL.md
  from any chat answer into the new **skill inspector** with one click and
  save it there. *Include SKILL.md* sends the inspector's version with a
  message for a review. New built-in skill `skill_authoring`. See
  [skills](concepts/skills.md).
- Flows: a flow or run without a result no longer leaves the result of the
  previously shown run in the inspector.
- Skill picker in the agent inspector (🧩 in the *Skills* field): project
  and built-in skills with description, tags, the tools they use and the
  start of their instructions; same dialog as the tool picker.
- A turn's steps are saved while it runs: a stopped or failed turn keeps
  the tool calls it made, with a closing line in the chat that the agent
  also gets in its next turn; turns cut off by a restart show as
  *interrupted*. New append-only tool call log (`tool_calls` table,
  `vaf tool-calls`). See [tools](concepts/tools.md#what-happened-history-and-tool-call-log).
- Mail: `imap_delete_email`, `imap_move_email` and `imap_set_flags` take a
  list of IDs (`email_ids`, up to 50): one IMAP command and one approval for
  the batch; the result lists IDs that were not found.
- The Workbench opens the last session and *Flows* the last flow and run of
  the project again (per browser), unless the dashboard or a flow result
  opens a specific one.
- Flow result in the inspector: a finished run shows its result (Markdown,
  table or JSON; copy, download, open the session in the Workbench; all
  step results), a failed run its error with *Retry at this step*. The flow
  file's new `output:` names the result (a step or an expression); default:
  the last step with a result. See [flows](concepts/flows.md#the-result-output).
- Default model `gemma4:12b` for chat and images (`VAF_DEFAULT_MODEL`,
  `VAF_DEFAULT_VISION_MODEL`): consistent tool calls in tests, one download;
  faster variant `bvassie/gemma4:12b-it-qat-mtp`. The setup check lists a
  model used for both only once.
- Tool picker in the agent inspector (🛠 in the *Tools* field): tools grouped
  by category with summary, approval and settings badges, details with
  description and parameters, filter, all/none per category.
- Every tool declares its category in `@ollama_tool(category=...)`;
  `/api/v1/tools` returns category, description, parameters, approval rule
  and settings; the [tool reference](reference/tools.md) lists the tools of
  a category in registry order.

### 2026-09-23
- Knowledge view: the files of `knowledge/` with their index status,
  *Update index* (only new and changed files; deleted ones leave the index)
  and *Rebuild* with progress, the chunks of a file, and a search
  playground showing why a chunk was found (meaning and keyword rank);
  `vaf knowledge reindex` skips unchanged files too (`--force` for all).
  Upload and delete files, new/delete folder in the folder selector. New page [knowledge](concepts/knowledge.md).
- Dashboard: what waits for you (review steps, approvals), runs and chats
  of the last days (also from `vaf`/cron) with filters, retry for failed
  flow runs, model usage per agent; a badge in the sidebar counts what
  waits ([getting started](getting-started.md#keeping-track-the-dashboard)).
  It is the start page; its right column shows model usage, project
  statistics and the Ollama/model status; 🧹 cleans up the run history.
- Built-in help: agents with the `vaf_help` skill answer questions about
  VAF from these pages (shipped with the installed version); new
  [getting started](getting-started.md) page.
- Tool reference generated from the tools' own metadata
  ([reference/tools.md](reference/tools.md)); `vaf tools [<tool>]` shows the
  same in the terminal.
- First start: the launcher checks Ollama and the configured models and
  offers to pull missing ones; `vaf setup`; a banner with *Pull* buttons and
  progress in the UI (the download continues when the page is closed).
- `vaf` command: `flow run/check/list/runs`, `knowledge reindex`, exit codes
  for cron, approvals in the terminal or rejected when unattended.
- Declared flow inputs: `inputs:` in the flow file, typed start form,
  checked at run start and by the consistency check; *Declare from steps*
  in the editor; new input/form type `list`.
- Knowledge search: the full-text half now searches the words of a question
  (it used to search the whole question as one phrase).
- Model aliases `model: default` / `default-vision`; the example agents use
  them.
- Images passed to a (sub-)agent reach the model; image names in a
  sub-agent prompt are attached.
- Sub-agents work with their caller's files; the chat shows a flow's
  running agent steps live.
- Configuration in one place (`config.py`, `VAF_*`), `.env.example` and
  `.gitignore` in new projects.
- Web tools reach public hosts only (`ALLOW_PRIVATE_HOSTS` for exceptions);
  project list endpoint removed; no `.env` values in `/projects/resolve`.
- Project selector in the sidebar (create, add by API key, switch).
- Create agents/tasks from their selectors, delete agents/tasks/flows in
  the inspector.

## Keeping the docs current

Docs change together with the code they describe: a change to the `vaf`
command updates `reference/cli.md`, a new setting goes into
`reference/configuration.md` (and `.env.example` or `config.py`), and every
user-visible change gets a line under *Recent changes*.

These pages are also the agents' help: the built-in `vaf_help` skill
(`src/visual_agent_forge/builtin_skills/vaf_help/SKILL.md`) serves them,
and the wheel ships them. So updating a page updates the help. A **new**
page needs a row in the skill's page map, and a new top-level folder an
entry in `pyproject.toml` (`force-include`); `tests/test_vaf_help_skill.py`
fails until both are there. An agent reads a long page by its outline, one
section at a time: no section may hold more than about 4,000 tokens of its
own text before its first sub-heading (the same test), so a long part gets
`###` headings (here: one per date).
