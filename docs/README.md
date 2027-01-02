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
| [Triggers](concepts/triggers.md): flows that start themselves (schedule, folder, mail, watch, webhook, after a flow, knowledge) | written |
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
| [Model benchmarks](reference/model_benchmarks.md): which models work as agents and flow builders, by model | written |
| [Meeting transcripts](reference/bench_meetings.md): the bench's meetings and the tasks a minutes flow should find | written |
| Agent, task and flow file fields (complete) | planned (flow fields are in *Flows*) |
| **Examples** | |
| [Arbeitszeugnis](examples/arbeitszeugnis.md): the German example pack (not in the release) | written |
| **Guides** (task recipes, e.g. "process invoices from the inbox") | planned |
| **Developer** | |
| [Writing a tool](developer/writing-tools.md): the decorator, injected parameters, safety rules, registering and testing a tool | written |
| Architecture, flow engine | planned |
| [Changelog](changelog.md): what changed before the last two weeks | kept current |
| [Roadmap](plans/roadmap.md), [flows roadmap](plans/flows_roadmap.md), [triggers roadmap](plans/triggers_roadmap.md), [manual test plan](plans/test_plan.md), [Build a flow: what we learned](plans/builder_journey.md), [release test plan](plans/release_test_plan.md) | kept current |

Each page follows the same order: a one-sentence pitch with an example,
when to use it, a walkthrough, the reference, and "under the hood" for
developers.

## Recent changes

Newest first, the last two weeks; older ones are in the [changelog](changelog.md). Details are in the pages above and in the git log.

### 2027-01-01

- Measured: all pairs of two models at once repeated (two to four runs
  each): beside the NPU the GPU model writes about 7% slower, the NPU
  model about 10%; two models on the GPU lose 42% on average
  ([model benchmarks](reference/model_benchmarks.md#the-npu-beside-the-gpu-two-models-at-once-2027-01-02)).
- `vaf bench --together`: after each model alone, the models run again all
  at once and the report compares writing, reading and total alone and
  together, with how long each ran beside the others: e.g. how much the
  NPU slows the GPU on a computer where both share the memory
  ([CLI](reference/cli.md#models-at-the-same-time---together)).
- [Model benchmarks](reference/model_benchmarks.md): two models at once
  (`vaf bench --together`): beside the NPU the GPU writes up to 13% slower,
  the NPU 1–18%; two models on the GPU lose 22–65%. Loaded one after the
  other, the NPU's first reading lost 17–22% (34–42% when loaded at once). The
  report of `--together` lists the run's model calls too, and the models
  are loaded one after the other before the prompts start together (a
  model loading beside the NPU slowed its first reading by a third).
- [Model benchmarks](reference/model_benchmarks.md): Qwen4 on the NPU in
  FastFlowLM's low-memory variant (the experts on the CPU, read from
  disk), half the RAM (14.7 against 30.4 GiB) for a third of the reading
  pace; the cache between turns held this time.
- [Model benchmarks](reference/model_benchmarks.md): Gemma 4 26B-A4B on the
  NPU (FastFlowLM, Q4_K) against the same model on Ollama's GPU: reading as
  fast, writing at a fifth (15.7 against 68–78 tok/s); a candidate for
  agents that read much and write little, such as `source_rater`.
- Dashboard: the card on the right has two parts, *Backends* and *VAF
  default models*. With the [VAF Router](reference/router.md#in-the-dashboard),
  *Backends* lists its servers: Ollama, the local Gufo and
  FastFlowLM with their versions and what runs now (model, context, minutes
  to the idle stop), and the servers with a url. Ollama's version shows with
  or without a router.
- The [VAF Router](reference/router.md): a small server speaking Ollama's
  API that sends each model name to its server: Ollama, another Ollama, or
  an OpenAI server (Gufo, llama-server, vLLM, a cloud provider), also on
  other machines, translated with tool calls streamed and the whole prompt
  counted. An agent picks its server by its model name (`model:
  qwen4-gufo`). `vaf router`, `vaf router --check`; `VAF_ROUTER_CONFIG`
  starts it with VAF ([configuration](reference/configuration.md)).
  Lemonade, tried first, streamed no answer with tools and counted only
  the prompt tokens not cached.
- Measured: Gufo's Qwen4 35B-A3B behind the router against Ollama's
  `gemma4:26b` and against the same Gufo behind Lemonade (a turn of
  2.9 s against 16.6 s) ([model benchmarks](reference/model_benchmarks.md#gufo-behind-the-vaf-router-against-lemonade-and-ollama-2027-01-01)).
- `vaf bench --warm`: the report no longer calls prompt 1 a cold start.
- Measured: Qwen3.5 9B on the NPU (FastFlowLM): reads nearly as fast as Gemma 4 E4B on the GPU, writes about 10 tok/s; a candidate for decision steps ([model benchmarks](reference/model_benchmarks.md#the-npu-through-the-vaf-router-fastflowlm-2027-01-01)).
- Measured: Qwen4 35B-A3B on the NPU (FastFlowLM) against the local Gufo: 17–24 against 145 tok/s writing ([model benchmarks](reference/model_benchmarks.md#the-npu-through-the-vaf-router-fastflowlm-2027-01-01)).
- Measured: NemoChonk Nano 95B-A7B on the local Gufo (experts partly from the SSD) against Ollama: about five times the reading, over twice the writing pace ([model benchmarks](reference/model_benchmarks.md#gufo-behind-the-vaf-router-against-lemonade-and-ollama-2027-01-01)).
- Measured: Gemma 4 E4B on the NPU (FastFlowLM) against Ollama's GPU: half the reading, a tenth of the writing pace ([model benchmarks](reference/model_benchmarks.md#the-npu-through-the-vaf-router-fastflowlm-2027-01-01)).
- Measured: Inkling 2 Mini and Qwen3.8 27B on the local Gufo against Ollama (Gufo gains most with a mixture of experts, little with the dense 27B) ([model benchmarks](reference/model_benchmarks.md#gufo-behind-the-vaf-router-against-lemonade-and-ollama-2027-01-01)).
- VAF Router: a local Gufo started on demand. A `gufo` model with
  `gufo_model` and without `url` is started by the router at its first
  request, replaced by another local Gufo model when one is asked for,
  stopped when idle; Ollama's chat models are unloaded before, so one
  heavyweight at a time holds ([router](reference/router.md#a-local-gufo-ollamas-feel-gufos-speed)).
- Local Gufo: its context comes from the agents' `num_ctx` as with Ollama
  (a larger one restarts it, a smaller one runs as it is); `context` in the
  router's file is now an optional limit. The router's page keeps servers
  with a `url` and the local Gufo apart, with where the local Gufo still
  differs from Ollama.
- VAF Router: a model name neither in its file nor in Ollama is reported with the file and its names; VAF says to check the name, not only to pull it.
- `vaf router --pull NAME` downloads a local Gufo model with Gufo's
  progress; the router starts a local Gufo with `--no-download`, so a model
  not downloaded yet is refused at once with the command named, not after
  a download nobody saw ([cli](reference/cli.md#the-router)).
- VAF Router: when podman's start of the local Gufo is refused over D-Bus (an old tmux session), the error says you may have to restart your terminal session ([router](reference/router.md#when-podman-refuses-crun-sd-bus-call-operation-not-permitted)).
- VAF Router: a local FastFlowLM, started on demand: an `flm` model
  without `url` is served by one `flm serve` the router starts at the
  first request and stops after an idle time, with the router and on
  unload (so `vaf bench` measures a cold start); a model not installed is
  refused, `vaf router --pull` runs `flm pull`
  ([router](reference/router.md#fastflowlm-kind--flm)).
- VAF Router: `kind = "flm"` for FastFlowLM (the NPU): context and
  capabilities read from it, its reading, writing and load times in the
  telemetry, `repeat_penalty` under its name, `stop` refused (it would be
  ignored) ([router](reference/router.md#fastflowlm-kind--flm)).
- `scripts/gufoctl`: start and stop Gufo models in podman containers, one per model and port ([router](reference/router.md#gufo-in-a-container)).

### 2026-12-31

- *Restart from here* was greyed out on a step added to a flow after the
  run passed that point (*Bibliography*'s new `merged`): such a step can
  be restarted from now ([flows](concepts/flows.md)). For a waiting
  *Bibliography* run: copy the new flow file, restart at `merged`; the
  documents are not read again.
- **Metadata of knowledge files**: the pencil of a file row in
  *Knowledge › Files* opens title, authors, year, kind, where it appeared,
  DOI and URL, beside the file's chunks. *Bibliography* takes saved data as
  it is (no model reads the file again) and marks the files it kept with a
  reason **needs attention** there, instead of you fixing them inside its
  review; it keeps what it read from every file (new tool
  `knowledge_metadata`), so the dialog starts from that ([knowledge](concepts/knowledge.md)).
  The chunk cards of the Knowledge view moved into a module of their own.
- The upload dialog of *Knowledge › Files* has an optional *Source URL*
  for a file you downloaded by hand: kept as its source like a download's
  ([knowledge](concepts/knowledge.md)). The URL goes with the next file;
  one that has another file already is refused.
- *Bibliography*'s review could not be sent with nothing ticked ("Delete
  is required"), nor *Collect sources*' with no source kept: both
  checklists are optional now.
- A review inside a condition (*Bibliography*'s check) showed twice under
  *Waiting for you*, once as the condition; and Trico's note on the
  waiting run named the condition without the review's message. Both
  list the review only.
- A PDF behind a URL without `.pdf` (`arxiv.org/pdf/2507.15917`) was saved
  as a web page: its raw bytes as `arxiv.org.md`, chunks of PDF syntax,
  no title for *Bibliography*. It is now kept as `2507.15917.pdf` and read
  like any PDF; other binary files behind a page URL are refused
  ([knowledge](concepts/knowledge.md)). Find files saved the old way with
  *Knowledge › Search* for `endobj`, delete them and add their URL again.
- A file of the same name from another source no longer replaces one in
  the knowledge base (`article.pdf` from two publishers, two pages titled
  "Introduction"): the new one gets the URL's host in its name,
  `article (arxiv.org).pdf`. Before, *Collect sources* could lose a source
  unseen, with its index and URL ([knowledge](concepts/knowledge.md)).
- `get_flow_run` with `find`: a text not in the result (or the step asked
  for) is looked up in every step; the answer reads it from the smallest
  step holding it and names the others. Trico looking for a source's URL
  in a *Collect sources* run needed ten calls and read 45,000 characters
  of page texts; now one call reads the candidates' list.
- *Bibliography* checks the folder first: duplicates (DOI, arXiv number,
  URL, title), documents not identified, a title that does not fit the
  file name, documents not read. A review lists them with their reasons,
  duplicates to drop ticked; the ticked files are deleted with their index
  (new tool `knowledge_delete`, for flows), the list marks the rest with ⚠
  ([knowledge](concepts/knowledge.md)). *Also as BibTeX* saves the entries
  as a `.bib` file too, for Typst, LaTeX, Pandoc or Zotero.
- *Knowledge › Files* moves files to another folder (folder icon on a
  row, or several ticked and *Move…*): they stay indexed and keep their source URLs, nothing is embedded
  again ([knowledge](concepts/knowledge.md)). Trico does the same with
  his new tool `knowledge_move` (asks first), e.g. to sort a large folder
  into sub-folders by subject for one dossier each.
- A source *Collect sources* could not load (paywall, 403, no text) waits
  as a placeholder in its folder: *Knowledge › Files* lists it with URL
  and error, *Upload file* takes the file you downloaded by hand and keeps
  the URL as its source. The flow's result names them instead of red
  boxes inside the run. `knowledge_add` has `placeholder_if_failed`,
  `title` and `url` (a work file's source); `knowledge_list_files` lists
  them under `not_loaded`, *Bibliography* under "Not read"
  ([knowledge](concepts/knowledge.md)).
- Reviews can have a `checklist` field: one row per item with a tick box
  and its label (a title as a link, a reason), *All*, *None* and a count.
  *Collect sources* reviews its candidates this way: the sources rated
  useful are ticked, a click on a title opens the page in a new tab.
  Before, a table above and a list of URLs below had to be matched by
  hand. Values that are not among the items are refused
  ([flows](concepts/flows.md#review-steps-hitl)).

### 2026-12-30

- *Summarize a document* (pack *text*) on a book: when the part summaries
  are more than one overview call can take (four parts' worth, by *Chunks
  per part*), they are combined in groups first and the overview is
  written from the groups' overviews. Keet's ontology engineering book gave
  43,000 tokens of part summaries, and its overview failed at a 32k
  context, so *Synthesize documents* left it out. Shorter documents get
  one overview call as before. Existing projects get it with
  `vaf examples update text`.
- One file per URL in the knowledge base: `knowledge_add`, the globe icon
  and `vaf knowledge add` refuse a URL taken before (also with a trailing
  slash, a `#…` part or after a redirect) and name its file; delete it to
  take a newer version. The same page again used to replace its file, and a
  second folder got a second copy that every search found twice.
- *Collect sources* (pack *text*): *Also scholarly papers (OpenAlex)* also
  searches OpenAlex, open access papers read from their PDF; one agent call
  turns the topic and the web queries into 2–4 short English terms for it
  (web queries carry words like "open access full text" that titles and
  abstracts do not), named in the review;
  URLs the knowledge base holds already are left out before reading and
  named in the review. The folder is a field of the review too: *Restart
  from* the review puts candidates into another folder without searching
  and rating again (a run's inputs stay as they were). Existing projects
  get it with `vaf examples update text`.
- New example flow *Bibliography* (pack *text*): a list of sources for a
  knowledge folder. An agent without tools reads each document's first
  chunks for authors, year, title, where it appeared and DOI (null for what
  the text does not say); the URL and the day come from the index, never
  from the model. Existing projects get it with `vaf examples update text`.
- New tool `knowledge_list_files`: the files of the knowledge base or a
  folder with their URL and retrieval date, language, first heading,
  chunks and status; Trico has it for "which sources do we have?" and
  reference lists. Agents found files only through search hits before.
- `write_text_file`: replacing a file by a text more than 40 % shorter waits
  for your approval, the card says both lengths. gemma4:26b, asked to edit a
  file, rewrote it and lost half; the warning in the tool's answer did not
  stop it. A flow's tool step with `replace` gets a check warning to set
  `approve: true`.
- Knowledge: a file taken from a URL (a web page, a PDF link through
  `knowledge_add`) keeps its URL; the file list and the chunk view show it
  as a link, `knowledge_search` names it in every hit (`source`). A
  downloaded paper had no trace of its link before.
- A chat with a long tool result (a paper read with `read_file`) and much
  thinking no longer falls behind the model and grows the server to many GB:
  a reader that is slower than the stream keeps only the newest state
  waiting, and the chat draws a running job at its timer's pace (0.2 s), not
  on every token. Measured with 4,000 thinking tokens after a 280 KB result:
  10 s and 355 MB, before not done after 300 s and 742 MB, still growing.
- Inspector (agents, tasks, skills, flows): a file whose frontmatter is not
  valid YAML (e.g. a key twice) shows why and in which line above the fields,
  which stayed empty without a word; *Save* refuses such a text with the same
  message instead of writing a file the form then cannot read.
- Model benchmarks: Ollama with 0.5 GB VRAM and 57 GB GTT (as fast, with
  `num_gpu 99` only), and Gufo against Ollama on the same agent turn (qwen4 and NemoChonk).
  `qwen4` as Trico, used for real: unfit (thinks on and on, chases phantoms).
  Two models side by side: Ollama unloads by an estimate far above what they take
  (`OLLAMA_NUM_PARALLEL` counts the context per slot).
- `scripts/backend_compare.py`: the same agent turn against Ollama and an
  OpenAI-compatible server such as Gufo, with time to first token,
  reading, writing and the cache per call; `--option` passes Ollama options
  such as `draft_num_predict=2`.
- `scripts/bench_table.sh`: `vaf bench` for several models in one
  Markdown table, with the peaks of VRAM, GTT and RAM while each model runs
  (Linux, AMD GPU); RAM without the GTT it also counts, so the three add up.

### 2026-12-29

- The `chart` template reports an unknown `kind` as an error: it drew
  every kind but `line` as bars, and a model that guessed `pie` said it
  was done with a bar chart.
- The notice on text that never arrived counts each digit as a token: a
  calculator call full of coordinates (qwen4 drawing a pie chart) counted
  as half its tokens and raised the notice although everything had
  arrived.
- The `chart` template draws pie charts too (`kind: "pie"`): one series,
  the shares and percentages computed in the template, an error for a
  second series, a negative value or a value missing. A model had said a
  pie could not be drawn in plain Typst and laid out something else.
- The `chart` template of `typst_documents` shows its unit once above
  the values instead of at each (a word like "Einheiten" broke every
  value's line), and the skill says that three bars are one series with
  three values: a series per bar left each bar off-centre.
- A notice (chat, log, run record) when far fewer tokens arrived than the
  model wrote: Ollama's qwen4 parser takes the `<tool_call>` token in a
  text about tool calls for a call and drops the rest of the answer without
  an error (a dossier ended mid-sentence after 7,000 characters of 5,056
  tokens). The run record now also shows each turn's notices.
- *Synthesize documents* has *Chunks per part* (`portion`) like *Summarize
  a document* and passes it on: before, its documents were always read in
  parts of 18 chunks. Same default, so a run without it is unchanged.
- The dossier check takes a date as one value, however it is written:
  2024-12-06 in the dossier is found as "December 6, 2024" (or "6.
  Dezember 2024") in a summary. Before, it reported "06" as a number in
  no summary.
- `knowledge_search`: `sub_path` may name one file (`contracts/lease.pdf`),
  then only its chunks are searched.
- The dossier check of *Synthesize documents* looks every quote of three
  words or more up in the knowledge base (`knowledge_search` per quote in
  each file it is cited for, no model; a first version searched the whole
  folder, and the right chunk was often not among its hits) and names the
  ones that are in no chunk of those files: qwen4 wrote most overviews in German for English pages, and
  the dossier quoted its own translation as the pages' words.
- *Collect sources* adds the pages you kept with `on_error: collect`: a
  page that fails to load now stays in the result with its error, and the
  pages after it are still added. Before, one failure ended the run.
- Flow editor: the choices of *On error* and *Output* say what they do in
  the list itself (the tooltip did not show while the list was open);
  tooltips everywhere are larger (13 px instead of 10).

### 2026-12-28
- *Synthesize documents* (pack *text*): the dossier task names the headings
  for an English question (Contradictions, Open questions, Sources not used);
  English questions had got French or Spanish headings. Existing projects
  get it with `vaf examples update text`.
- *Summarize a document* (pack *text*): a part without anything on the focus
  answers with the fixed line "Nothing on the focus." (a small model had
  copied the rule's wording instead), and an overview starts with what the
  document says, the missing part of the focus last (an opening "does not
  contain" made *Synthesize documents* set such pages aside). Existing
  projects get it with `vaf examples update text`.
- Memory: a private fact (the default) is again a note for this conversation
  and goes with it; a shared one (`is_private: false`) is kept for the
  project, for every agent. Trico stores what he should know later (facts
  about you, your rules for him) shared. Private facts stored since
  2026-09-24 stay readable for their agent. Existing projects get the
  template agents' wording with `vaf examples update`. The passes of a
  flow's loop share their run's private facts, so a list can grow pass by
  pass ([flows](concepts/flows.md)).

### 2026-12-27
- *Summarize a document* (pack *text*): a focus that compares (several models,
  several questions) no longer makes the parts about one of them "nothing on the
  focus"; both summarizer tasks say that a piece of the focus counts. Existing
  projects get it with `vaf examples update text`.
- README: the install of the pre-release by its tag (`…VisualAgentForge.git@0.1.0rc1`)
  as a command of its own, apart from starting VAF.

### 2026-12-23
- Example flow *Summarize a document* (pack *text*): the license at the
  end of a Project Gutenberg e-book is left out like a reference list
  (two of 43 model calls for *Frankenstein*). Existing projects get it
  with `vaf examples update text`.
- *Summarize a document*: the summaries are in the language of the
  document again, also with an English focus (a German book came back in
  English: the tasks' own language won over the agent's rule).

### 2026-12-22
- Chat: a file attached again (the same one in a new session) is taken;
  before, the attach button did nothing until the page was reloaded. An
  attached PDF, image, Markdown or text file shows in the inspector at
  once, and on a click on its chip ([Getting started](getting-started.md#first-chat)).

### 2026-12-21
- `calculator` takes a list: `[40 * 467.3, 20 * 60.0]` gives `Results: 18692,
  1200` in the list's order (before: an error, and 23 values of a
  portfolio were 23 calls) ([Tools](reference/tools.md#calculator)).
- An answer Ollama stops (an invented tool name like `calculate`,
  arguments that are no JSON, "token repeat limit reached") no longer ends
  the turn: the answer is dropped, the model is told what went wrong and
  answers again, up to twice ([Agents](concepts/agents.md)).
- `get_current_datetime` also gives the Unix time of now and of 00:00
  today (`unix`, `today_start_unix`): a time an API gives in Unix seconds
  is dated by comparing, its age by a subtraction with `calculator`, not
  converted in the model's head ([Tools](reference/tools.md#get_current_datetime)).

### 2026-12-20
- Tool results go to Ollama with the tool's name in `tool_name` (Ollama's
  field; it dropped the `name` sent before). Models whose template shows
  the name, such as muse-glimmer-1.5, failed with 500 "tool message has no
  name or call ID"; others now see which tool a result came from.
- *Build a flow*: a script returning `{"text": …}` is no longer taken for
  text (the check had turned a right `steps.x.text` into `steps.x`); a
  correction that sends its flow without the task and agent files of the
  round before keeps those the flow still names
  ([Flows](concepts/flows.md#build-a-flow)).
- Trico looks at the project's flows (`list_flows`) before a job of
  several steps (pages to search and read, several files, adding to the
  knowledge base, something to send or file), so a flow like *Collect
  sources* does it with its rating and review ([Agents](concepts/agents.md#built-in-agents)).
- Flow check: a script that reads a review's button and whose result a
  later loop goes over counts as reading it; the warning "no condition
  reads the button clicked" no longer comes for it ([Flows](concepts/flows.md#review-steps-hitl)).
- Model benchmarks: `mistral-5-nano` and `muse-glimmer-1.5` measured;
  `mistral-5-nano` builds flows as well as `qwen3.8:27b` in half the time,
  with 51 GB ([model benchmarks](reference/model_benchmarks.md#in-short-which-model-for-what)).

### 2026-12-18
- `vaf_default` and `vaf_max` have a shorter prompt (about half): an order
  of when to answer from knowledge, load a skill or use a tool, what to do
  when a tool fails; the block on physics and units and the many MUSTs are
  gone. `vaf bench` and chats as before ([Agents](concepts/agents.md),
  [model benchmarks](reference/model_benchmarks.md)). `code_review_agent`
  named two tools that do not exist (`web_search`, `analyze_file`).
- The builders' skills: an agent with tools says what to do when a tool
  fails; a task with an `output_schema` asks for no reasoning in the answer
  (thinking or a step before does it); one short example where the format
  is not obvious. From a dossier on prompts for local models, checked
  against our own runs ([Tasks](concepts/tasks.md), [Agents](concepts/agents.md)).
- *Synthesize documents*: its check also reports a source cited in the text
  and still listed as not used, and a bracketed label that is no file name
  (a made-up source).

### 2026-12-17
- `move_file` with an empty `target_folder` renames a file in the work
  folder (or copies a project file into it); `workbench/…` as a target
  folder is refused instead of made a project folder ([Tools](concepts/tools.md)).
- `write_text_file`, `edit_text_file` and `read_file` take more text and data
  files: CSV, TSV, XML, SVG, TOML, LaTeX and Typst, still no scripts and no
  HTML; the preview of an SVG runs no JavaScript ([Tools](concepts/tools.md)).

### 2026-12-13
- [Flows roadmap](plans/flows_roadmap.md): an idea, an agent step retried
  with the message of the script that checks its output.
- [Roadmap](plans/roadmap.md) D11: drawings as SVG, a tool `render_svg`
  (idea), with what tries with a drawing agent showed.

### 2026-12-12
- `edit_text_file` and `read_file` take a Typst document's kept `.typ`, as
  `render_typst` and the skill `typst_documents` say: a correction no longer
  means writing the whole markup again ([Tools](concepts/tools.md)).
- An agent's answer: what it writes after a tool call starts a new paragraph
  instead of being glued to the sentence before.

### 2026-12-11
- `vaf --version` shows the installed version; the version is now
  0.1.0rc1, the first pre-release ([CLI](reference/cli.md)).
- The UI keeps its state in `.nicegui/` in the data folder, no longer in
  the folder VAF was started from (from another user's home it failed)
  ([Configuration](reference/configuration.md)).
- Example packs have English names: `documents`, `tables`, `decisions`,
  `weekend_trip` (were German); `vaf examples add` with an unknown name
  no longer lists the hidden German pack ([Getting started](getting-started.md)).
- [Release test plan](plans/release_test_plan.md): a minimal run of about
  two hours ahead of the full plan; the [roadmap](plans/roadmap.md) (E 6)
  has the two tests that fail now and then on CI.
- README: the "less proven" line is gone; new: what a built flow needs
  from you (the prompts); the
  [roadmap](plans/roadmap.md) has deleting a project as an idea.
- Flow check: a syntax error in a python block no longer hides the
  flow's other problems; both come in one report, so a correction fixes
  them in one round ([flows](concepts/flows.md#the-builder-checks-its-own-flows)).
- [Model benchmarks](reference/model_benchmarks.md): how we measure (one
  computer, defaults, real tasks mostly in German) and that the page is
  no ranking; qwen4's weak German noted as German, English not measured.
- [Flows](concepts/flows.md#build-a-flow): the builder builds the
  mechanics, a person sharpens the prompts after the first run, with the
  run record and the review's corrections; the [flows roadmap](plans/flows_roadmap.md)
  has the review as a source for that as an idea.
- [Flows roadmap](plans/flows_roadmap.md#a-planner-with-small-writers-measured-2026-12-1011):
  a planner with small writers, measured: the planner decides the
  quality, small writers suffice when the mechanics hold, for a strong
  model a plan adds only time; not taken into VAF.
- `flow_authoring`: `think: false` only for short judgments of small items
  in a loop; a step that reads a whole text or part and decides who,
  what, which keeps the largest model with thinking, in a loop too
  ([flows](concepts/flows.md)).
- `flow_authoring`: a task that pulls items out of a text lists an item
  it cannot complete with the field empty instead of leaving it out
  ([flows](concepts/flows.md)).
- `vaf_builder` and `vaf_flow_writer` have `num_ctx: 98304` (was 65536):
  qwen3.8:27b thinking at `medium` filled 64k drafting the minutes flow
  ([agents](concepts/agents.md)).

### 2026-12-10
- `flow_authoring`: a line with separators read back after a review is
  split first and each field stripped after; an empty field is a value
  ([flows](concepts/flows.md)).
- *Build a flow*: a correction that sends only the task or agent it fixed
  keeps the flow and the other files of the round before; it was checked
  with the flow the build started from, and the new flow was lost
  ([flows](concepts/flows.md#build-a-flow)).
- `vaf knowledge reindex` and the Knowledge view's update of all folders
  notice another embeddings model than the index's and index every file
  again, instead of counting them as unchanged; `--force` is no longer
  needed for it ([knowledge](concepts/knowledge.md)).
- [Model benchmarks](reference/model_benchmarks.md#embeddings-models-compared-2026-12-10):
  three embeddings models on the Raumfahrt set: `qwen3-embedding:0.6b`
  nearly as good as the 4b on place 1, `embeddinggemma-2` (without its
  prefixes) as good within the first five, ten fewer on place 1.
- The flow check says "There is no flow to check: (No answer: the context
  was full …)" when the builder's context ran out, instead of a YAML error
  about that note, so the correction round writes the flow again
  ([flows](concepts/flows.md#the-builder-checks-its-own-flows)).
- [Model benchmarks](reference/model_benchmarks.md#other-models):
  `flint-1.1` is right in the bench and, without thinking, faster than
  `gemma4:26b` (18 / 15 s); thinking, it writes 7,500 tokens a prompt.
  `think: false` for it as a comment in `vaf_default` and `vaf_max`.
  `llama3.3:70b`, with more memory for the GPU: right, but 186 / 85 s at
  5 tokens a second; `ripple-preview` again: right, 302 / 279 s. `flint-1.1` as a builder: 2 of 6, with or without
  thinking ([flow builders](reference/model_benchmarks.md#flow-builders-compared)).
  How a Ryzen AI Max splits its memory between VRAM
  and GTT, with AMD's advice for ROCm ([memory](reference/model_benchmarks.md#memory-what-ollama-ps-says-and-what-the-card-holds)).

### 2026-12-08
- The flow check warns when a step after a review reads the version from
  before it (what a form field showed, or what a script made it from)
  instead of the field the person edited ([flows](concepts/flows.md)).
- `write_text_file` says where it writes (the chat's or flow run's work
  folder in the workbench, in a loop the pass's folder) and refuses a
  name with a folder, which it used to cut to the file name
  ([tools](concepts/tools.md)).
- The agents of a new project carry the options measured for gemma4 and
  qwen4 as comments: gemma4, the default model, needs nothing; for qwen4
  `think: low` and `draft_num_predict: 2`, and Qwen's sampling without
  thinking where an agent sets `think: false`. Who chose qwen4 uncomments
  them ([agents](concepts/agents.md)). So they are seen: `vaf setup`
  says so after choosing a chat model other than gemma4, and the agent
  view shows a note while the agent's file has options measured for its
  model still commented out.
- [Model benchmarks](reference/model_benchmarks.md#measured-with-vaf-bench-flow-2026-12-07):
  qwen4 without thinking with Qwen's sampling for it: no answer broke
  off, 86 %, but none of the tasks nobody took on. In a chat its German
  is clearly weaker than qwen3.8:27b's or gemma4:26b's.

### 2026-12-06
- `vaf bench-flow`: measures models in a flow. A fixed meeting flow of the
  bench runs with each model in every agent step on the four meeting
  transcripts (one call extracts every task, the review is answered
  unchanged, a mail draft per person); the report has the times, the
  extraction's pace and the list counted against a key per transcript:
  tasks found, the right person, the traps, what is wrong, and the lines
  no key matched for a person to read. Runs alternate between the models.
- `cli.py` split: the bench and knowledge commands in modules of their own.
- *Build a flow*: the builder's skill `flow_authoring` has a rule for items
  that build on each other: waves, a loop per level and a script between
  them that hands each item the results of the ones it names, by id, not
  position (a loop's items do not see each other's results; a planner
  flow passed only descriptions). Its writer `vaf_flow_writer` reads the
  docs only for one concrete question, at most two sections: for a large
  request qwen3.8:27b read nine and filled its 64K context before it
  answered. The qwen4 comment in the builders' agent files says 3 of 6
  right in the comparisons.
- The builder's skill `flow_authoring`: an empty answer of a model is a
  failure, not a result (a task with an output schema let qwen4 answer a
  mail with `{"result": ""}`, valid JSON); the script after the step
  names it, and fields later steps read are required.
- The builder's skill `flow_authoring`: JSON only where a script reads
  the fields; a judgment a person reads (a verifier's assessment, a
  letter) is text. Under a schema, thinking models wrote empty or garbled
  answers in three runs of the planner flow.
- The builder's skill `flow_authoring`: what a later step or the person
  must be able to check (sources, sums, data read, completeness) is done
  in steps of the flow, not inside an agent's tool calls; what an agent
  says about its own work is no proof. A recipe for checkable sources
  (search as tool steps, a script checks every URL against the hits) is in
  `concepts/flows.md`, *A big job in small steps*.
- `vaf bench-flow` without thinking (`think=false`): qwen4 88 % in 37 s a
  run and every task nobody took on, once breaking off mid-answer;
  gemma4:26b 83 %, gemma4:12b 77 %, gemma4:e4b 72 % in 17 s; thinking took
  two to three times the time for five points at most.
- `vaf bench-flow` with one thinking level for all (`think=low`, draft 2):
  qwen4 and gemma4:26b equal at 88 % (qwen4's lead of the day before was
  its default `high`), gemma4:12b 82 %, gemma4:e4b 72 % in 30 s a run; the
  times halved with the mails no longer thinking. Two more wordings and an
  optional task in the keys.
- `vaf bench-flow` fairer: the mail agent runs without thinking (with
  their defaults gemma4:12b and 26b thought 2,000 tokens a mail), the
  report names each agent's options ("think: the model's default" where
  none was set) and the tokens a mail took, and every deadline the
  meetings name is checked (a column *Dates*). The results so far are
  marked as measured with each model's default thinking.
- Roadmap: a plan for a library of sub-flows (research with checked
  sources, figures by script, a text draft, a check against the goal,
  task extraction) in an example pack, and the Hermes planner flow built
  on them.
- `vaf bench-flow`, first real runs (four per model and transcript): qwen4
  found 226 of 244 meeting tasks, gemma4:26b 212 (it leaves out the tasks
  nobody took on), in a quarter less time; of the small ones `gemma4:e4b`
  found 77 % in 36 s a run (`gemma4:12b` 80 % in 277 s), `gemma4:e2b` as
  much with more wrong people, `gpt-oss:20b` 73 % and erratic.
  The count got sharper on these runs: a merged line stands for each of
  its person's tasks, two names ("Michael und Sarah") count for either,
  text in brackets does not decide which task a line is, a follow-up a
  strict reading counts is no duplicate.
- Model benchmarks: with `gemma4:12b` everywhere the planner flow beats
  the chat, also a chat told the method (plan, parts one by one, research
  first, a check): that chat called no tool, said it had searched, and
  confirmed its invented sources in its own check.
- Model benchmarks: a planner flow against one chat message for the same
  workshop goal: the chat in 91 s complete and consistent, the flow in
  19.5 minutes with an empty mail and verifier; where a flow should win.
- *Build a flow*: the example inputs shape the inputs and the trial, not
  the prompts (a rule in the skill `flow_authoring`, and a question of the
  design review): a planner flow built with a workshop as its example had
  a verifier asking for the workshop's schedule and invitation, whatever
  the goal.
- The trial of *Build a flow*: an example input that is a sentence with a
  colon ("Bereite einen Workshop vor: einen Ablaufplan, …") is the value of
  the flow's input; it was read as a name no input has, and the trial did
  not start ("'Ziel' is required"). `ziel: …` with a second colon in the
  value works too.
- The trial of *Build a flow*: a script that fails on a sample of a
  model's answer (the message holds "(sample of step …)") is a hint, not
  an error, saying to keep a check that is right for real answers. As an
  error, a correction round turned a planner flow's check of dependencies
  into dropping unknown ones silently.
- The builder's skill `flow_authoring`: what a person edits in a review is
  read back strictly (an error naming the line, never skipped or filled
  with a default), and every step after the review reads the edited
  field.
- Flows roadmap: an idea, several small models against one large one
  (three small extractions with a vote or union against one large one,
  measured with `vaf bench-flow`, on one and on two computers).
- Model benchmarks: the page is ordered by model (gemma4, qwen3.8, qwen4,
  inkling-2-mini, gpt-oss, nemotron, others, cloud), then the builders
  compared, meetings, Ollama and the hardware, reranking; a third of its
  length. *In short*: qwen4 is the fast candidate for agents and chat in
  place of gemma4:26b, not a builder of first choice; the builders are
  qwen3.8:27b, then inkling-2-mini. The meetings' task lists moved to
  [meeting transcripts](reference/bench_meetings.md).
- Model benchmarks: the three builders compared a second time; over both
  runs qwen3.8:27b six of six right without a round (about 50 minutes),
  inkling-2-mini five of six (30), qwen4 three of six (20).
- *Build a flow*: the line on the trial run ends with the items each step
  gave ("dedupe hits 6; scrape 5 (1 failed); filter sources 0"), so a step
  that drops everything shows in the result, not only in the check.
- The trial of *Build a flow*: a loop with nothing to go over is an error
  when a script made that empty list out of a list of texts (a filter
  testing for a record where the step gives text); empty input, failed
  items or records filtered by their values stay a hint. qwen4 and qwen3.8:27b each built a *sources* that rated
  nothing, and the hint alone started no round.
- Model benchmarks, *In short*: qwen3.8:27b is the builder again, qwen4 the
  fast one (read its flow before you trust it).
- Model benchmarks: qwen4, qwen3.8:27b and inkling-2-mini as builders side
  by side. qwen3.8:27b all right without a round (49 minutes), inkling all
  right (28.5), qwen4 fastest (22) with a broken *sources*; the check's rule
  on doubled backslashes caught its first real case.

### 2026-12-05
- README: *What it is good at* instead of a list of use cases: the patterns
  VAF is made for, each with an example, and that the blocks make other
  processes too (the employment reference, a pack not in the release, is
  out); the builder models as measured this week.
- Model benchmarks: two more builder runs, qwen4 and qwen3.8:27b. Read
  again, qwen4's *minutes* merges duplicates by similar or the same words,
  never by meaning; *In short* now names qwen4 the fast builder and
  qwen3.8:27b the thorough one, by graphics memory (32 GB and 24 GB cards).
- Model benchmarks, *In short*: `qwen4` (`think: high`, `draft_num_predict:
  2`) is the recommendation for building flows with 64 GB, qwen3.8:27b for
  32 GB; the builders' comments name qwen4's two lines.
- *Build a flow*: a frontmatter marked with `----` (four or more dashes) is
  repaired to `---` with a warning, like a value that needs quotes; qwen4
  lost a build to it.

### 2026-12-04
- *Build a flow*'s check: an answer that ends inside a code block names the
  fence the block opened with and says to close each block with its own
  fence, before "or it was cut off at the context limit". It said "most
  likely the context was full" when qwen4 had mixed fences of four, five
  and six backticks at a third of its context.
- The session history counts the tool calls' arguments and leaves long
  texts in them out of older turns (a file written with `write_text_file`
  is all in its call: three versions of a guide were 23,000 tokens the
  budget did not see, and every later prompt overflowed a 64k context).
  When even outlines do not fit, the newest turn is outlined and the oldest
  turns go. A call that runs into the end of its context says so in the
  chat instead of a blank answer.
- `edit_text_file` and `apply_text_edits`: an edit without `new` (or an
  insertion without `text`) is an error that names the key it had, and
  nothing of the call is applied; `"new": ""` deletes. Before, a missing
  `new` deleted the passage and counted as a change: qwen4 wrote
  `new_text` and took four passages out of a document one by one.
- A rule for `on_error` in loops (flows page, the builder's skill and the
  design review's question): `collect` for data from outside and whenever a
  later step pairs the results by position, `continue` only for results
  that stand alone, none when a missing item makes the result wrong. The
  check reports a `continue` loop whose results a script gets together
  with the list the loop goes over (qwen4 built one: ratings joined with
  pages by index).
- Model benchmarks: qwen4 (56.4B, new in Ollama 0.40.21) as `vaf_default`:
  right, writing 54 tokens a second and reading new ones at 830–910, as
  fast as gemma4:26b; 47 s and 26 s for the two prompts with its default
  thinking (`high`), 31 s and 19 s with `think=low`; with
  `draft_num_predict=2` instead of its own 4 it writes 67 tokens a second;
  both together 28 s and 16 s (gemma4:26b 24 s and 23 s). While building it
  took 25.5 GB of graphics memory (part of its 56.4B is an n-gram table
  in RAM).
- Model benchmarks: qwen4 as a flow builder (`think=medium`, a draft of
  2): all three requests built in 13 minutes (qwen3.8:27b 38–56), writing
  62–67 tokens a second in long drafts; *sources* and *reminders* right,
  *minutes* in one part for usual lengths. With `think=high` 19 minutes,
  better designs (parts as asked, duplicates merged by word overlap), more
  rounds for slips of form; `temperature=0.8` brought nothing (one round
  less, a weaker *minutes*), qwen4 stays at its own 1.0. A second run with
  `high`: all three right, no review concern, a round of form in each.
  Four runs with `high`: 11 of 12 builds right, one lost to form (a
  frontmatter opened with `----`).
- The agents VAF ships carry measured options for inkling-2-mini and qwen4
  as comments in their files (`vaf_flow_writer`, `vaf_builder`, Trico,
  `vaf_default`, `vaf_max`): uncomment the lines of the model in use.
- The session history the model gets changes in steps, for Ollama's cache:
  the window moves `VAF_HISTORY_TURNS` turns at once (5 to 9 turns with the
  default), and the older turns lose their skills and long results only at
  those steps. Before, the oldest turn dropped out on every prompt, and
  Ollama read the whole history again each time (25,000 tokens: about 25 s
  with gemma4:26b, two minutes with qwen3.8:27b).
- Configuration: Ollama's own settings for VAF (`OLLAMA_KEEP_ALIVE`,
  `OLLAMA_NUM_PARALLEL`, `OLLAMA_MAX_LOADED_MODELS`): an unloaded model
  loses its cache.

### 2026-11-29
- Model benchmarks: inkling-2-mini after its update writes 38 tokens a
  second as an agent (25–28 before), but its long builder drafts only
  28–29; the builds took as long as before. As Trico: tools used very
  well, a matter-of-fact tone, 18–28 tokens a second: too slow, gemma4:26b
  stays.

### 2026-11-27
- The flow check reports doubled backslashes in a flow's scripts as errors:
  `"\\n".join(…)` is a backslash and an n, not a line break, and
  `r"\\d"` matches a backslash and a d. inkling-2-mini wrote them in each
  of its last three bench runs; they ran without an error, so the trial
  did not see them, and now a correction round fixes them.
- A review's field prefilled with data is shown whole: a JSON text as
  indented JSON (before, the display's cut at 20,000 characters went into
  the field, and a list sent back unchanged came back cut). The trial of
  *Build a flow* answers with the same text: it wrote a Python repr per
  line, a script reading the JSON failed, and a builder lost its rounds.
- `vaf_flow_reviewer` thinks briefly (`think: low` instead of `false`):
  qwen3.8:27b raised 3 concerns instead of 8, none wrong, in about two
  minutes a review.
- Model benchmarks: a second reviewer run with `think: low` (6 concerns in
  two runs, none wrong; qwen3.8:27b found a doubled `\\n` in a script).
- Model benchmarks: qwen3.8:27b as the design reviewer of inkling-2-mini's
  builds: 8 concerns, 2 on a real weak spot (with advice towards another),
  none on the two faults in the scripts' code.
- The trial of *Build a flow*: a tool's text argument that gets a whole
  record (a hit `{url, title, snippet}` as the URL) is an error that names
  the field to take, also inside a loop with `on_error: collect`, where the
  failures looked like the pages' trouble and passed as a hint.
- `vaf bench-build --reviewer-option KEY=VALUE`: Ollama options for the
  reviewer; `--option` is the builder's only (before, the reviewer got the
  builder's thinking and sampling).
- The trial of *Build a flow* answers a review with its form's defaults
  rendered, as the person would see them: a review prefilled with the list
  the step before made (`default: "{{ steps.format }}"`) gave the trial
  that text, a script reading the answer failed on it, and a builder lost
  its correction rounds on an error a real run does not have.
- *Build a flow* writes with a built-in agent of its own, `vaf_flow_writer`:
  `vaf_builder` without `check_flow_draft` and `flow_building_blocks`. The
  flow lists the building blocks and checks every answer around it;
  `vaf_builder`'s prompt told it to do both itself, and qwen3.8:27b
  checked one draft three times, filling its context. `vaf_builder` stays
  the Workbench's builder. A project copy of `vaf_builder` with another
  model (e.g. a cloud model) for *Build a flow*: make it of
  `vaf_flow_writer` now.
- `vaf bench`: the report writes the memory as "loaded … by ollama ps" and
  says that this figure can be several GB off what the graphics card holds.
- Model benchmarks: a second build of all three requests with
  inkling-2-mini, `think: medium`: all right, no errors, 21 minutes
  (Ollama 0.40.19-rc0, about 4 GB less memory, the same speed); a third on
  the fixed web: *sources* and *reminders* right, *minutes* merged
  duplicates only by text. qwen3.8:27b on the fixed web: all three right,
  51 minutes (*minutes* alone 39: it called the check itself three times).
  Both again as `vaf_flow_writer`: qwen3.8:27b broke *sources* (it read the
  page texts as records), inkling-2-mini's *minutes* failed on a trial
  error fixed since. `inkling-2-small:cloud`: all three right at the
  first draft in 3 minutes for about 7 cents, *minutes* merging by meaning.
  With every fix in place both local builders built all three right:
  qwen3.8:27b in 38 minutes, inkling-2-mini (`medium`) in 26. A second
  round: qwen3.8:27b broke *sources* (it passed the whole hit as the URL),
  inkling-2-mini's *minutes* was weak (a part per turn).
- The trial of *Build a flow*: a script that fails because it reads a loop
  the trial cut short (five page texts against 24 URLs) is a hint, not an
  error that costs a correction round.
- `vaf bench-build`: *sources* searches and reads a fixed web (the same
  pages every run, a paywall and a landing page among them), not the
  internet.

### 2026-11-26
- Model benchmarks: inkling-2-mini as a flow builder at three thinking
  levels against qwen3.8:27b. With `think: medium` it built two of three
  requests right in 6 to 7 minutes (qwen: 8 to 17), *minutes* with
  duplicates merged only by text; `high` five times as slow, `low` broke
  *sources*.
- *Build a flow*: "answer with just the changed agent or task, the flow
  stays as it is" is only said when a flow is changed; for a new flow the
  builder is told the flow file always belongs to its answer (inkling-2-mini
  took the rule literally and answered a correction with the agent alone,
  which cost a round of 16 minutes).
- The project key that was written into the code before projects had a UI
  is no longer imported on a first start (only `VAF_API_KEY` is).
- `include_thinking_history` is `auto` by default: the thinking of earlier
  turns is left out for gemma4 (its guidelines) and kept for other models
  (qwen3.8 wants it; it keeps Ollama's cache across turns). Before, every
  agent had `false`, wrong as soon as the default model was not gemma4.
  `true`/`false` in an agent file still decide; the inspector offers *auto*,
  *kept*, *left out*; the telemetry and `vaf bench` say what it came to.
- `calculator`: several calculations in one expression (`a - b, c - d`)
  get "one expression per call" instead of "use '.' for decimals", which
  sent a model looking for a decimal comma it had not written; a list
  (`[a - b, c - d]`) gets the same advice instead of "does not produce a
  number".
- Model benchmarks: inkling-2-mini, new in Ollama (right every time,
  slower than gemma4:26b, more memory; measure again after the next
  Ollama update).

### 2026-11-25
- Dependencies with known vulnerabilities updated (pillow 13, urllib3,
  aiohttp, soupsieve, h2, multidict, brotli, certifi); `pip-audit` finds
  none.
- Task and agent prompts are rendered in Jinja's sandbox: a template
  (a model may write task files) cannot reach Python objects.
- The UI's storage cookie is signed with a secret made per install
  (`storage_secret` in the data folder) instead of one fixed in the code.
- CI runs ruff (errors, unused and undefined names); its findings are
  fixed.
- CI checks the types of the API schemas, the endpoints and `backend/core`
  with mypy.
- Security review:
  - VAF answers only requests addressed to its own names (localhost, the
    `VAF_HOST` addresses, the hosts of `VAF_API_URL` and `VAF_PUBLIC_URL`):
    a web page that points its name at 127.0.0.1 cannot use the UI.
  - Mail triggers with `senders` ask DNS only for the sender's domain (a
    stranger's signature whose DNS never answers held up every later mail)
    and do not count signatures over part of the text (`l=`).
  - A drafted agent with `auto_approve` is an error of the flow check.
  - Filing refuses `Agents/` and other spellings of the folders that
    define what runs (macOS, Windows).
  - A webhook signature header with other than ASCII letters is a wrong
    signature (401), not a server error.
  - SECURITY.md and tools say that reading from the web needs no approval
    and a URL can carry data.
- README: new screenshots from real runs: *Build a flow* beside the block
  editor, the dashboard with its triggers, an agent's turn with approval
  and telemetry.

### 2026-11-24
- Docs: [Writing a tool](developer/writing-tools.md), the first developer
  page: a tool's shape, `@ollama_tool`, the injected `_` parameters, the
  rules (files, URLs, settings, no silent cut), registering and testing.
- Docs: triggers have a page of their own, [Triggers](concepts/triggers.md)
  (was a section of *Flows*); *Recent changes* keeps the last two weeks,
  older days are in the [changelog](changelog.md).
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

## Keeping the docs current

Docs change together with the code they describe: a change to the `vaf`
command updates `reference/cli.md`, a new setting goes into
`reference/configuration.md` (and `.env.example` or `config.py`), and every
user-visible change gets a line under *Recent changes*; days older than two
weeks move to the [changelog](changelog.md).

These pages are also the agents' help: the built-in `vaf_help` skill
(`src/visual_agent_forge/builtin_skills/vaf_help/SKILL.md`) serves them,
and the wheel ships them. So updating a page updates the help. A **new**
page needs a row in the skill's page map, and a new top-level folder an
entry in `pyproject.toml` (`force-include`); `tests/test_vaf_help_skill.py`
fails until both are there. An agent reads a long page by its outline, one
section at a time: no section may hold more than about 4,000 tokens of its
own text before its first sub-heading (the same test), so a long part gets
`###` headings (here: one per date).
