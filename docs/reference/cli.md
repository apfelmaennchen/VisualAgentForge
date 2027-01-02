# The `vaf` command

**Run flows without the UI, from a terminal, cron, a systemd timer or the
Windows Task Scheduler, in the same projects and with the same run history
as the UI.**

```bash
vaf flow run weekly_report -i client=miller
```

`vaf` is installed together with `visual-agent-forge` (`uv tool install …`
or `uv sync` in a clone; in a clone call it as `uv run vaf …`).

## When to use it

- **Scheduled work:** a weekly client report, a nightly inbox triage, a
  monthly invoice check.
- **Scripts:** start a flow from another program and read the result as JSON.
- **Quick checks:** `vaf flow check` finds wrong agent/task names and unmapped
  variables without spending LLM time, e.g. before committing a flow.

Use the UI when you want to watch a run step by step, answer review steps or
approve tool calls: a CLI run is a separate process, so the UI lists it (in
the *Dashboard* and the flow's run list) but does not stream it live.

## Walkthrough

```console
$ vaf projects
* demo                      Demo                           /home/anna/VisualAgentForge/projects/demo

$ vaf flow list
example_review                 Research with review  [inputs: topic:text]
summarize_document             Summarize a document  [inputs: file:text, focus:text, portion:number]
weekend_trip                   Weekend trip planner  [inputs: home:text, destinations:list, travel_mode:choice]

$ vaf flow check example_review -i topic="heat pumps"
✔ example_review: no problems

$ vaf flow run ui_demo -i strict=false --session cli-test
▶ ui_demo · run 41ccf509-… · session cli-test
  running         topics
  completed       topics
  running         research
  running         research[0].websearch
  running         research[1].websearch
  failed          research[0].websearch
  failed          research[1].websearch
  failed          research

Run 41ccf509-… · flow ui_demo · session cli-test
Status: failed · Step 'research[0].websearch' failed: [Errno 111] Connection refused
  completed       topics (0.0s)
  failed          research (1.4s)
    error: [Errno 111] Connection refused
      failed          research[0].websearch · gemma4:12b (1.4s)
        error: [Errno 111] Connection refused
…
$ echo $?
1
```

(Here Ollama was not running, so the agent steps failed and the exit code is 1.)

## Commands

| Command | What it does |
|---|---|
| `vaf --version` | The installed version (also in the UI's footer) |
| `vaf projects` | Lists the projects; `*` marks the one active in the UI |
| `vaf examples list` | The example packs with title and description; `*` marks those in the project; see [example packs](../getting-started.md#first-project) |
| `vaf examples add <pack> …` | Adds packs to the project (with everything their flows and agents use); existing files you changed are kept and listed |
| `vaf examples update [<pack> …]` | Brings packs up to date (default: the core and every pack in the project): files you did not change are replaced by the template's, changed ones are kept and listed; `--force` replaces them too |
| `vaf flow list` | Lists the flows of a project with their declared inputs (`name?` = optional) |
| `vaf flow check <flow>` | Consistency check without LLM calls; with `-i` also checks the inputs |
| `vaf flow run <flow>` | Starts a run and waits for its end; prints progress and a report |
| `vaf flow runs [<flow>]` | Recent runs: time, status, flow, session, run id, error |
| `vaf flow record <run id>` | Writes the [run record](../concepts/flows.md#the-run-record) (what happened, as Markdown) into the run's work folder and prints where; `--print` prints the record instead |
| `vaf triggers list [<flow>]` | The flows' [triggers](../concepts/triggers.md): on/off, schedule, next time, last fire |
| `vaf triggers on\|off <flow> [<trigger>]` | Switches a trigger on or off (default: the flow's only trigger); a running VAF picks it up within half a minute |
| `vaf triggers fire <flow> [<trigger>]` | A test fire in this process: the trigger's inputs and session, now (a folder trigger: its oldest new file; a mail trigger: the newest matching mail, left where it is; a watch trigger: one look, the first event, or what the tool returned; a webhook: its `example` as body; after another flow: its newest matching run; knowledge: the most recently indexed document); waits for the run like `flow run` (same exit codes; 4 when its previous run is still going or no new file is there) |
| `vaf knowledge reindex` | Indexes new and changed files of the project's `knowledge/` folder (or one sub-folder), removes deleted ones; see [knowledge](../concepts/knowledge.md) |
| `vaf knowledge add <url>` | Loads a web page into `knowledge/web/` (another folder with `--folder`) as Markdown with its headings and indexes it; Wikipedia articles with their tables and infobox. A URL taken before is refused (its file is named; delete it first for a newer version); see [knowledge](../concepts/knowledge.md) |
| `vaf knowledge eval` | Measures the knowledge search with the questions of the project's `knowledge_eval.yaml`: per question the place of the right chunk in the search, on the meaning side, on the keyword side (and after reranking), then top 1 / top 5 / MRR, compared with the previous run; see [measuring the search](../concepts/knowledge.md#measuring-the-search). Exit code 1 when the file is missing or invalid or a question failed |
| `vaf setup` | Checks Ollama and the configured models, pulls missing ones; `--models` chooses them |
| `vaf bench [<model> …]` | Measures models as agents on this computer: the same two chat prompts with tool calls for each model, a report like the chat's telemetry; see [measuring models](#measuring-models). Exit code 1 when a model failed |
| `vaf bench-build <model> …` | Measures models as flow builders: the same requests built with *Build a flow*, each model as its writer `vaf_flow_writer`; unattended, takes hours; see [measuring builders](#measuring-builders). Exit code 1 when a build did not complete |
| `vaf bench-flow <model> …` | Measures models in a flow: the bench's meeting flow on its transcripts, every agent step on the model, the review answered unchanged, the task list counted against a key; see [measuring models in a flow](#measuring-models-in-a-flow). Exit code 1 when a run did not complete |
| `vaf tools [<tool>]` | Lists the tools, or shows one with its parameters (`--markdown`: the [tool reference](tools.md)) |
| `vaf tool-calls` | The log of tool calls agents made, oldest of the newest N first: time, ✔ ran / ✘ failed or refused / – not run, tool, approval, arguments, agent, session; results of failed calls below. See [tools](../concepts/tools.md#what-happened-history-and-tool-call-log) |

`<flow>` is the flow's id: its file name in `flows/` without `.md`.

### Options

| Option | Commands | Meaning |
|---|---|---|
| `--project`, `-p` | all but `projects` | Project slug or id. Default: the project active in the UI; if there is none and only one project exists, that one |
| `--input`, `-i KEY=VALUE` | `flow run`, `flow check` | A flow input; repeat for several. A value starting with `[` or `{` is read as JSON |
| `--inputs-file FILE` | `flow run`, `flow check` | A JSON object with inputs; `-i` values override it |
| `--session`, `-s` | `flow run` | Session to run in. Default: a new session per run. Runs in the same session share the chat history (if the flow enables it) and the work folder |
| `--skip-checks` | `flow run` | Start even if the consistency check reports errors |
| `--json` | `flow run`, `triggers fire` | Print only the final run state as JSON (for scripts) |
| `--status`, `--limit` | `flow runs` | Filter by status; number of runs (default 20) |
| `--print` | `flow record` | Print the record (Markdown) instead of the path of its file |
| `--folder` | `knowledge reindex`, `knowledge add` | Only this sub-folder of `knowledge/`; for `add` the folder the page goes into (default `web`, created if missing) |
| `--force` | `knowledge reindex` | Index unchanged files too. Not needed after changing the embeddings model: `reindex` of all folders notices it and indexes every file again |
| `--init` | `knowledge eval` | Create `knowledge_eval.yaml` with an example question |
| `--file` | `knowledge eval` | Another questions file instead of the project's `knowledge_eval.yaml`, e.g. the test set in VAF's source (`tests/data/hybride_suche/knowledge_eval.yaml`); its runs are compared only with runs of the same file |
| `--rerank` | `knowledge eval` | Also measure reranking by the chat model (a call of `VAF_RERANK_MODEL` per question) |
| `--rerank-decision` | `knowledge eval` | Also measure reranking by System One (`VAF_DECISION_MODEL`, a call per question); with `--rerank` both on the same candidates |
| `--keyword-weights` | `knowledge eval` | Also measure the hybrid search with other keyword weights (the meaning side counts 1), e.g. `0.75,0.5,0.25`: one column `kw 0.5` per weight, on the same search, no reindexing; the weight in use is `VAF_KNOWLEDGE_KEYWORD_WEIGHT` |
| `--reranker` | `knowledge eval` | Also measure reranking by a dedicated reranking model (`VAF_RERANKER_MODEL`); every reranking column also reports its seconds per question |
| `--rerank-candidates` | `knowledge eval` | How many hits the rerankings read (default `VAF_RERANK_CANDIDATES`, 10) |
| `--rrf-k` | `knowledge eval` | Also measure the hybrid search with other k of the rank fusion, e.g. `10,20,30` (a column `k 10` each; with `--keyword-weights` every combination, `k 10 kw 0.5`); in use: `VAF_KNOWLEDGE_RRF_K` |
| `--json`, `--no-save` | `knowledge eval` | The results as JSON; do not keep this run for the next comparison |
| `--session`, `-s`, `--job` | `tool-calls` | Only the calls of this session (with its sub-sessions) or job |
| `--limit`, `--results`, `--json` | `tool-calls` | Newest N calls (default 50); also show results of successful calls; as JSON |
| `--yes`, `-y` | `setup` | Pull without asking (scripts, provisioning) |
| `--with-vision` | `setup` | Also pull `VAF_DEFAULT_VISION_MODEL` when it differs from the default model (then it is optional) |
| `--with-decisions` | `setup` | Also pull `VAF_DECISION_MODEL`, the model of [decision steps](../concepts/flows.md#decisions-decision) (optional, several GB) |
| `--agent A,A` | `bench` | The project template's agents to run each model as, e.g. `vaf_slim,vaf_default,vaf_max` (default `vaf_default`) |
| `--thinking-history`, `--no-thinking-history` | `bench` | `include_thinking_history` for the agents: keep the thinking of earlier turns or leave it out, whatever the model (default: the agent's, `auto`: left out for gemma4, kept for other models; the report's model lines say which). The *Model calls* lines show the effect on the cache: prompt 2's first call |
| `--together` | `bench` | After each model alone, run the models again all at once (each its own session) and compare |
| `--warm` | `bench` | Do not unload a model before its first prompt (no cold start) |
| `--num-ctx N`, `--option KEY=VALUE` | `bench`, `bench-flow` | Ollama options for all models and agents, over the agent's own (`num_ctx`, e.g. `think=false`, `draft_num_predict=4`; repeatable) |
| `--transcript NAME,NAME` | `bench-flow` | The meeting transcripts to run the flow on (default all): `besprechung`, `besprechung_lang`, `strategie_meeting`, `crm_meeting` |
| `--runs N` | `bench-flow` | Each transcript N times per model (default 1); the runs alternate between the models |
| `--note TEXT` | `bench`, `bench-flow` | Written into the report, e.g. your hardware: `"Ryzen AI Max 385, 64 GB, Vulkan"` |
| `--json`, `--no-save` | `bench` | The results as JSON; do not keep the report in `~/VisualAgentForge/bench/` |
| `-v`, `--verbose` | all (before the command) | Log info messages to stderr: `vaf -v flow run …` |

### The router

`vaf router` runs the [VAF Router](router.md) in the foreground: Ollama's
API in front of OpenAI servers (Gufo, llama-server, a cloud provider) and
other Ollamas, chosen by the model name. It reads `VAF_ROUTER_CONFIG`, else
`~/VisualAgentForge/router.toml`, or the file given. `vaf router --check`
asks each server of the file whether it answers and ends (exit code 1 if
one does not). With `VAF_ROUTER_CONFIG` set, starting VAF starts the router
too; run it on its own for `vaf` commands without the UI.

`vaf router --pull NAME` downloads a local Gufo model of the file (a `gufo`
model with `gufo_model` and without `url`) with Gufo's own progress, and
ends once it is there; for a local FastFlowLM model (`flm` without `url`)
it runs `flm pull`. The router starts a local Gufo without downloading,
so a model not downloaded yet is refused at once with this command named:

```console
$ vaf router --pull qwen3.8-gufo
Model qwen27-q4 is not installed; downloading it to /home/gufo/.local/share/gufo/models
Downloading 19.73 GB over 16 connections
…
Installed qwen27-q4
✔ qwen3.8-gufo: qwen27-q4 downloaded
```

### Setting up models

`vaf setup` checks that Ollama answers (at `OLLAMA_HOST`) and that the
models VAF is configured to use are installed:

```console
$ vaf setup
Ollama: http://localhost:11434
  ✘ gemma4:12b                   chat + vision – agents with model: default and default-vision
  ✔ qwen3-embedding:4b           embeddings – the knowledge base
Pull gemma4:12b? [Y/n]
   gemma4:12b: pulling 1a2b                   35% of 8.1 GB
   …
   ✔ gemma4:12b installed
```

The models are `VAF_DEFAULT_MODEL`, `VAF_BUILDER_MODEL`,
`VAF_DEFAULT_EMBEDDINGS_MODEL` and `VAF_DEFAULT_VISION_MODEL` (see
[configuration](configuration.md#app-settings)). `vaf setup --models` asks
for them as the first start does: a size (*Small*, *Standard*, *Large*:
the models measured for that much GPU memory) or *Custom* (the installed
ones are listed, the defaults suggested, cloud models allowed on request),
and saves them in `~/VisualAgentForge/.env`. For a chat model other than
gemma4 it then says whether the project agents carry options measured for
it as comments.
By default chat and vision use the same model (`gemma4:12b`), listed and
pulled once; a different vision model is optional (`--with-vision`). Cloud models (`…-cloud`)
are never pulled. Without a terminal, `vaf setup` only reports unless you
pass `--yes`. Exit code 0 when all required models are there.

`vaf setup` also shows the Ollama version and what decision steps need:
their model (`VAF_DECISION_MODEL`, optional: marked `·` until it is pulled
with `--with-decisions`) and a warning when the server is older than
v0.35. Only `vaf setup` mentions them; the first start and the UI's banner
do not ask for an optional model of many gigabytes.

The same check runs when `visual-agent-forge` starts (it asks in the
terminal, or prints a hint), and the UI shows a banner with *Pull* buttons.

### Measuring models

Which model, which options? `vaf bench` answers it for your computer
rather than ours:

```console
$ vaf bench gemma4:12b gemma4:26b --note "Ryzen AI Max 385, 64 GB, Vulkan"
$ vaf bench gemma4:12b --agent vaf_slim,vaf_default,vaf_max
```

Each model runs the same two prompts as a chat would, as the project
template's `vaf_default` (or the [default agents](../concepts/agents.md#three-default-agents)
named with `--agent`: every model as every agent), with its tools, skills
and options, in a temporary copy of the template, through the job worker
and the agent loop. Nothing of your projects is touched. Weather data
comes from a stand-in tool (`bench_weather_forecast`: made-up hourly
forecasts, the same on every computer, no network), which the agent gets
instead of the `open_meteo_weather` skill, so the model is measured and
not a weather service.

1. The model is unloaded, then asked for the forecast of Hamburg and
   Munich: a cold start, as after a reboot or switching models.
2. In the same session: Berlin and Cologne, and which of the four cities
   is warmest tomorrow. The model is loaded and Ollama has the start of
   the context cached, as for a follow-up question in a chat.

Then the model is unloaded again, so the next one starts with free memory
(`--warm` skips both).

The report has a row per prompt, with the numbers of the telemetry under a
chat answer: load, prefill and generation (seconds, tokens, tokens per
second), tools, total, context used. *Cities* says whether the model looked
up the prompt's cities (and which other tools it called); *Warmest*
whether the last line of its answer names the right city (known from the
stand-in's numbers). Below the table, what Ollama says about each model
(`ollama show`: size, quantization, capabilities) and its memory while
loaded, as `ollama ps` says it ("loaded 18.4 GB by ollama ps"). That is
Ollama's own figure, and it can be several GB off what the graphics card
holds, in both directions: on a Ryzen AI Max (2026-11-27) it said 17 GB
for qwen3.8:27b and 24 GB for inkling-2-mini, `amdgpu_top` showed about
23.5 and 22 GB. For a model with a draft head (MTP) it may report less
than the weights take (the report says so). Measuring graphics memory
the same way on every system and vendor is not simple, so the bench does
not try: check with your system's tools (`nvidia-smi`, `amdgpu_top`,
Activity Monitor) if it matters.

#### Models at the same time: `--together`

```console
$ vaf bench gemma4-26b-flm gemma4:26b --together
```

After each model's run alone, the models run again all at once, each in
its own session with the same prompts: unloaded first, then loaded one
after the other (the router's local Gufo first, whose start unloads
Ollama's chat models) with the agent's context, and only then started
together, so no model reads or writes while another one loads. A second
table shows that run; a third compares each model alone and together:
writing (tokens per second over both prompts), reading (the first call,
which reads the whole prompt), the total, and *Beside the others*: the
share of its run while another model ran. A model that finishes early
leaves the other one alone for the rest, so its slowdown looks smaller
than it is; the share tells. Below, each model call of the run together,
as for the runs alone: which call was slow.

For what it answers: on a Ryzen AI Max the GPU and the NPU (FastFlowLM
through the [VAF Router](router.md)) share one memory; the NPU takes no
compute from the GPU, but memory bandwidth. Two Ollama models together
need room for both (`OLLAMA_MAX_LOADED_MODELS`, the memory). Refused: one
model, the same model twice, several `--agent`s, more models than
`VAF_MAX_PARALLEL_JOBS`, and two models of the router's local Gufo (it
serves one at a time); one of them beside FastFlowLM or Ollama works.

`scripts/bench_table.sh` runs `vaf bench` for several models and puts
them side by side in one Markdown table: load time, writing and reading
speed (only the tokens really read, not those from the cache), VRAM and
GTT from the amdgpu driver and RAM (without the GTT, which is system RAM
and counts in "used" RAM too, so the three add up), their peaks while the bench runs
(sampled every second, as the bench unloads the model at its end; other
loaded models are unloaded first), and the context. `--option`
applies to every model, `model@key=value,…` to one:
`scripts/bench_table.sh --option think=low qwen4 qwen4@draft_num_predict=2`.
Above the table it lists the hardware (CPU, RAM, GPU with its VRAM and
GTT), the OS and kernel, Ollama's version and the date. Linux with an AMD
GPU (the amdgpu driver) only: elsewhere it stops with a message.

`scripts/backend_compare.py` sends one agent turn, shaped like a VAF chat,
to Ollama or to an OpenAI-compatible server (Gufo, llama-server): a long
system prompt with tools and a question (about 6,500 tokens), the answer
and a document of about 5,000 tokens, a follow-up. Per call: time to
first token, reading (only what was not in the cache), writing, the share
from the cache, reasoning tokens. Run one server at a time; each `run`
appends to `backend_compare.jsonl`, `table` puts the runs side by side:
`python3 scripts/backend_compare.py run ollama --model qwen4 --think low`,
`python3 scripts/backend_compare.py run openai --url http://127.0.0.1:8081 --model Qwen4-35B-A3B --think low`,
`python3 scripts/backend_compare.py table`. `--option key=value` passes an
Ollama option (e.g. `draft_num_predict=2`); an OpenAI server sets its own at its start. It measures speed only, not
whether VAF works with the server (VAF talks to Ollama's API).

Last, every model call of each prompt: the prompt's tokens as Ollama
reported them, the prefill seconds, the tokens generated. Ollama may
report a call's whole prompt even when it took most of it from its cache,
so the *Prefill* column's tokens can add up to more than the context; the
seconds tell whether the cache served the call. The first prompt's first
call read everything (cold): its pace (`6,919 · 29.9 s (231 T/s, all
read)`) is the model's reading pace. A later call of a turn shows the
tokens added since the call before and their pace (`12,600 (+5,546 new) ·
26.8 s (207 new T/s)`): close to the cold pace, the cache served the start
and only the new part was read; far below it, the whole prompt was read
again. A tool result of 5,700 tokens takes a model reading 200 tokens a
second half a minute even from the cache.

**Notes** under it say what the numbers mean when a model differs: a
first prompt smaller than the agent's system prompt and tools make (its
chat template leaves the tools out: it cannot call them, whatever `ollama
show` says), and calls that read their whole prompt again although it had
only grown (no cache: every tool round, or every new message of the
session, costs a full prefill), and a model
that called no tool although it had them (the start of its answer, and
whether it wrote the call as text). What we
measured so far, with what it shows: [model benchmarks](model_benchmarks.md).

The report is saved as Markdown and JSON in `~/VisualAgentForge/bench/`;
the Markdown is ready to paste into an issue. Cloud models (`…-cloud`) run
too (only their total time is known). Measure with the options you will
use, e.g. `--option think=false` for a thinking model in a chat. The
agents run with `VAF_DEFAULT_CONTEXT`; `--num-ctx` sets another size for
all, but below what the agent needs Ollama shortens the prompt and the
numbers mean little: the report's *Context* column shows how full it got.
(Measured: a weather agent with four tools and one skill, two cities: 13.7k
of 16k; `vaf_max` with every tool: about 33k.)

### Measuring builders

`vaf bench` measures a model as an agent; *Build a flow* asks more of it:
a whole flow file from a request, then corrections of what the check
finds. `vaf bench-build` builds the same requests with each model as
`vaf_flow_writer` (the writer of *Build a flow*), one after the other, in a copy of the project template
(your project is not touched):

```console
$ vaf bench-build qwen3.8:27b qwen3.6:35b gemma4:26b gpt-oss:20b --note "Ryzen AI Max 385, 64 GB, Vulkan"
$ vaf bench-build gemma4:26b --task reminders --reviewer gemma4:26b
```

The requests (`--task`, default all): `sources` (*Collect sources*:
search, read, rate, a review, `knowledge_add`; its trial searches the
web; the project copy has no example *Collect sources*, so nothing is
copied), `reminders` (payment reminders from a CSV the bench puts into
the work folder: a script, a review, one draft per customer) and
`minutes`, the hardest: tasks from a meeting transcript the bench puts
into the work folder (parts, merging, a review that edits the list, one
draft per person, tasks nobody took on; what a right flow does:
[model benchmarks](model_benchmarks.md#the-minutes-challenge)). Each build
gets the request's example inputs, so a draft without errors gets a
trial. `sources` searches and reads a fixed web during the bench, not the
internet: live hits change from run to run and can all want a captcha,
and then the trial reads nothing. Its example queries give five hits
after a duplicate, among them a paywall that fails and a landing page
under 2,000 characters, so a right flow keeps three. `--reviewer MODEL` adds a design review by that model to every
build; `--option` and `--num-ctx` set the builder's Ollama options,
`--reviewer-option` the reviewer's (without it the reviewer keeps its
own, `think: low`): a builder's thinking level and sampling are for its
model, not for another model reviewing its drafts.
Between models the last one is unloaded.

The report has a row per build: status, minutes, the errors each check
found (`3 → 1 → 0`: the draft, then each correction), the last check,
whether the trial ran, the number of steps (and with a reviewer, its
concerns); below it each round's seconds, tokens and fullest context.
It is saved with every built flow and the run record of every build in
`~/VisualAgentForge/bench/<time>_build/`: whether a flow is good is for
you to read there. The bench does not run the flows it built (they wait
for your reviews). Several models take hours (a dense 27B model about
10 to 20 minutes per build): start it in the evening; the progress lines
on stderr carry the time.

### Measuring models in a flow

`vaf bench` sends two chat prompts; a flow asks something else of a
model: one step that judges a whole text and many short ones after it.
`vaf bench-flow` runs one fixed flow of the bench with each model in
every agent step, in a copy of the project template (your project is not
touched), on the bench's meeting transcripts:

```console
$ vaf bench-flow gemma4:26b qwen4 --runs 2 --note "Ryzen AI Max 385, 64 GB, Vulkan"
$ vaf bench-flow qwen4 --transcript besprechung_lang --option think=low --option draft_num_predict=2
```

The flow (*Tasks from a meeting (bench)*): one agent call extracts every
task of the whole transcript (who, what, until when; merged, corrections
and hand-overs followed, tasks nobody took on apart), a review shows the
list, a script groups it per person, one agent call per person drafts a
mail, nothing is sent. The bench answers the review with the list as it
stands, as a person who changes nothing.

The transcripts (`--transcript`, default all): `besprechung` (775 words,
the build task *minutes*), `besprechung_lang` (3,900 words, 29 tasks),
`strategie_meeting` (1,100 words, corrections and hand-overs) and
`crm_meeting` (700 words, a task with a condition); what each holds:
[meeting transcripts](bench_meetings.md). `--runs N` runs each one N
times; the runs alternate between the models (A, B, A, B), each starts
cold. `--option` and `--num-ctx` set the Ollama options of every agent
step (without them the agents keep their own and the model's defaults),
except that the mail agent always runs with `think: false`: a short mail
from a given list needs no thinking, and with their defaults some models
thought 2,000 tokens a mail, which the run then measured instead of the
extraction. Without `--option think=…` the extraction thinks as each
model's default says, so models are compared with different settings;
for a fair comparison give the same level to all (`think=low`, or
`think=true` / `false` for a model whose thinking is only on or off),
and once `think=false`.

The report has a row per run: the total time, the extraction's seconds,
tokens and writing pace, the mails (drafted of people, in seconds, tokens
a mail), and the list counted against the transcript's key: tasks found,
of those with the right person, of those with a deadline in the meeting
the ones with the right deadline, the traps passed (the corrected date,
the hand-over, tasks nobody took on, a task for everyone), and what is
wrong (wrong person, wrong date, listed twice, no task). Below the table
the options each agent ran with per model ("think: the model's default"
where none was set). Below it per run the
missed tasks and the lines no key matched: those are for you to read,
a mistake or a wording the key's patterns miss
(`bench_data/meeting_keys.yaml`). It is saved with each run's record in
`~/VisualAgentForge/bench/<time>_flow/`.

### Inputs

If a flow **declares its inputs** (see [flows](../concepts/flows.md#inputs)),
`vaf` converts the values to the declared types, applies defaults and
refuses unknown or missing ones before anything runs:

```console
$ vaf flow run example_review
Flow 'example_review' was not started: Flow inputs: 'Topic' is required.
```

A `list` input takes one item per line, commas, or a JSON array:

```bash
vaf flow run brand_research -i 'brands=["tesa", "nivea"]'
vaf flow run brand_research -i brands="tesa, nivea"
```

Flows without declarations accept any inputs; the check then only makes sure
every `{{ inputs.x }}` the steps use is given.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Run completed (or: check found no errors) |
| 1 | Run failed or was cancelled |
| 2 | Not started: unknown project or flow, invalid inputs, check errors |
| 3 | The run waits at a review step: answer it in the UI (Flows › Run), the run then continues there |
| 4 | The same flow is already running in the same session (see locks); `triggers fire`: the trigger's previous run is still going |

### Approvals

Sensitive tool calls (sending an email, deleting mail, writing to an API)
need a person. The UI cannot approve a CLI run, so:

- **In a terminal** `vaf` shows the call and asks `Approve? [y/N]`.
- **Unattended** (cron, no terminal, or `--json`) the call is rejected at
  once, and the agent gets the reason. To let a scheduled flow send mail,
  add the tool to the agent's `auto_approve` list — deliberately, per agent.

### Locks

With `--session`, a lock file (`.forge/locks/<flow>__<session>.lock` in the
project) prevents two runs of the same flow in the same session, e.g. a cron
job that fires while the previous run is still busy (exit code 4). A lock
left behind by a crashed run is taken over automatically. Runs without
`--session` get a new session each time and never block each other.

## Scheduling

While VAF runs, a flow can schedule itself with
[triggers](../concepts/triggers.md)
(switched on in the Flows view or with `vaf triggers on`). cron, systemd or
the Windows Task Scheduler with `vaf flow run` work without VAF running:

### cron (Linux, macOS)

```cron
# Every Monday at 7:00. PATH so cron finds vaf (uv tool installs to ~/.local/bin)
PATH=/home/anna/.local/bin:/usr/bin:/bin
0 7 * * 1  vaf flow run weekly_report -p demo -i client=miller --session weekly-miller >> ~/vaf-cron.log 2>&1
```

Ollama must be running at that time (`ollama serve` as a service does that).
Settings such as `OLLAMA_HOST` or `VAF_DEFAULT_MODEL` are read from
`~/VisualAgentForge/.env`, so cron needs no extra environment.

### systemd timer

```ini
# ~/.config/systemd/user/vaf-weekly.service
[Service]
Type=oneshot
ExecStart=%h/.local/bin/vaf flow run weekly_report -p demo -i client=miller --session weekly-miller

# ~/.config/systemd/user/vaf-weekly.timer
[Timer]
OnCalendar=Mon *-*-* 07:00
Persistent=true
[Install]
WantedBy=timers.target
```

`systemctl --user enable --now vaf-weekly.timer`; logs with
`journalctl --user -u vaf-weekly`.

### Windows Task Scheduler

Action *Start a program*: `%USERPROFILE%\.local\bin\vaf.exe`, arguments
`flow run weekly_report -p demo -i client=miller --session weekly-miller`.

## Under the hood

- Source: [`src/visual_agent_forge/cli.py`](../../src/visual_agent_forge/cli.py);
  tests: `tests/test_cli.py`.
- Runs **in-process**: the CLI uses the same `FlowRunManager`, executor and
  project database as the UI. SQLite runs in WAL mode, so the UI and a CLI
  run can write at the same time.
- Declared inputs are validated by `validate_form_values` in
  `FlowRunManager.start` — the same code path as the UI and the REST API.
- Approvals: `ApprovalRegistry.decider` (see `approval_service.py`) replaces
  the wait for the UI inside a CLI process.
- Logs go to stderr (warnings only unless `-v`), so stdout stays clean for
  `--json`.
- Not yet: `vaf job run` for a single agent/task, and live progress of CLI
  runs in an open UI.
