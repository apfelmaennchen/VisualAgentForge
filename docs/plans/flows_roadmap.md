# Flows Roadmap

> Status: draft · Last update: 2026-09-23

This document is the working plan for finishing **Flows** in Visual Agent Forge,
plus the documentation effort that goes with it. It supersedes the earlier
draft ("Architecture refactoring & design / new node types / dynamic
sub-agents") and is based on a review of the code at commit `5426444`.

The project-level plan (tools, CLI, dashboard, knowledge UI, audit trail,
review) is in [`roadmap.md`](roadmap.md).

---

## 1. What a flow is (and is not)

A flow is a **pure orchestration layer**. It is a `.md` file with YAML
frontmatter that strings together building blocks which already exist as
their own `.md` files:

- **Agents** (`agents/*.md`): who does the work (model, tools, skills, system prompt)
- **Tasks** (`tasks/*.md`): what to do (prompt template, inputs, response format)
- **Scripts** (inline in the flow body or external): deterministic glue code

A flow adds only control flow on top: order, loops, branches, human checkpoints.
All real work runs as normal **jobs** inside a **session**, so every agent step
is already persisted in the session history and can be inspected with the chat
UI. Flows must stay that way: no hidden state that is not visible as files,
jobs or sessions.

---

## 2. Where we stand

| Item from the old plan | State |
|---|---|
| Dispatcher / strategy pattern instead of index loop | ✅ `NodeDispatcher` + `BaseStepHandler` |
| `FlowExecutionContext` | ✅ |
| Agent / script handlers | ✅ |
| Loop (`over`, `item_var`, `concurrency`, `output_mode`) | ✅ |
| Loop with `flow_ref` | ⚠️ accepted by validation, ignored by the handler (silently returns `[]`) → ✅ runs the sub-flow per item (M2) |
| Condition node | ❌ only the enum value, no handler, no `then_steps`/`else_steps` |
| HITL / `AWAITING_INPUT` | ❌ |
| `restart_from_step`, `request_resume(input_overrides)` | ❌ endpoints probe for them via `hasattr` and silently fall back |
| Synchronous sub-agent as tool call | ✅ `run_sub_agent` |
| Dynamically generated sub-flows | ❌ |
| Flow frontend | ❌ `flow_ui.py` calls `api_client.flows` and `jobs.start_flow`, neither exists |

Further findings from the review:

- **Run errors are lost.** `_run_flow_background_task` writes `tracker.status` /
  `tracker.error` behind `hasattr` checks, but the tracker has neither field.
  A failed run keeps looking like "running".
- **No live updates.** `on_step_update` in `endpoints/flows.py` is `pass`.
- **`flow_exec_id` never reaches the telemetry.** `agent_handler.py` reads
  `context.flow_execution_id` / `context.execution_id`; the value lives in
  `context.tracker.execution_id`. The chat UI additionally reads the key
  `flow_execution_id`, while the schema calls it `flow_exec_id`. As a result,
  rebuilding a flow run from the session history does not work today.
- **Silent template failures.** If a Jinja input fails to render, the agent
  receives the raw template string (only a log warning).
- **Lossy value passing.** `{{ steps.x }}` is rendered to text and parsed back
  via `json.loads` / `ast.literal_eval`.
- **Parallel loops fail as a whole.** With `concurrency > 1`, one failing
  iteration aborts all others (`asyncio.gather`), with no error policy.
- **Run state is in-memory only** (`TRACKER_STORE`), lost on restart.

---

## 3. Guiding principles

1. **Files are the source of truth.** Flows, agents and tasks are `.md` files.
   The UI edits those files; it never keeps a shadow model. Comments and
   formatting in the files survive every edit.
2. **Same pattern as jobs.** Shared contracts in `visual_agent_forge/schemas/`,
   SSE through the broadcaster, a store in the frontend, render components that
   only render. No hand-built dicts on the wire.
3. **Reuse before rebuild.** Agent steps are jobs, so the flow UI shows their
   live stream via the existing `/jobs/{id}/stream`. The live step rendering of
   `ChatUI` becomes a shared component.
4. **Pragmatic users first.** Flows should be readable for people who organise
   their work in Excel and email: clear start forms, human checkpoints, and a
   run report you can read or forward.
5. **Every milestone ships tests** (no Ollama needed) and English comments,
   and reviews the code it touches.

---

## 4. Milestones

### M1: Make flows observable and controllable

Goal: the existing agent/script/loop example flows can be started from the UI
and watched live.

> **Status: done** (backend `76e71ee`, frontend run view in the following commit).
> Decisions made on the way:
> - The addressable flow id is the **file name** (without `.md`/`.flow.md`);
>   the frontmatter `id` is metadata only.
> - Loop iterations run in sub-sessions `<session>/<loop_step_id>_<i>`.
> - `restart_from_step` works on top-level steps; the restarted step starts
>   again at attempt 1. *Resume* after a failure retries the step (attempt + 1).
> - Step mode (`auto_pause_after_step`) belongs to the run, not to the UI toggle.
>
> Open follow-ups: ✅ migrate `ChatUI._render_live_job` to `LiveStepsView`;
> `example_flow.md` tags a code block `#pdate` whose function is `hello`;
> the chat's session dropdown does not group flow sub-sessions yet; delete the
> now unused `chat_ui/stream_renderer.py` (✅ removed).

1. **Explicit run state** instead of `hasattr`/`setattr`:
   - `FlowRunState`: `status` (`running`, `paused`, `awaiting_input`,
     `completed`, `failed`, `cancelled`), `error`, inputs, current position.
   - `StepRunState` per step: status, timestamps, `job_id`, result, error,
     attempt counter.
   - Real `request_pause()`, `request_cancel()`, `restart_from_step()`
     (purges downstream results).
2. **Step paths** for nested steps, e.g. `research_loop[2].websearch`. Used by
   events, the UI and restart.
3. **Lean persistence** in the project SQLite: one `flow_runs` row per
   execution with the run state as JSON. Agent step details stay in the
   session/job history (no duplication). This is needed because script
   results, loop/condition results and waiting HITL steps exist nowhere else,
   and a HITL step may wait overnight across a restart.
4. **Contracts in `schemas/flows.py`**: run request/response, status, and
   `FlowStreamEvent` (`run_status`, `step_status`, `awaiting_input`, `stop`).
   The first event on every stream is a full snapshot, so the UI can attach to
   a running flow at any time.
5. **SSE endpoint** `GET /flows/executions/{id}/stream` via `JobBroadcaster`.
   `step_status` carries the agent step's `job_id`, and the UI subscribes to
   `/jobs/{id}/stream` for the live agent output.
6. **Quick fixes:** fix `flow_exec_id` in `agent_handler.py` and in the
   chat UI key, surface run errors, and move the flow request/response models
   from `backend/schemas/flows.py` to `schemas/flows.py`.
7. **Tests:** executor with fake handlers (order, pause, cancel, failure,
   restart), event schema round-trips.

### M2: Complete the control flow

> Status: items 1, 2 and 5 done (see "Condition and HITL" below); 3, 4 and 6 open.

1. Extract a shared **`run_step_sequence()`** from the loop handler; loop,
   condition and sub-flow all use it.
2. **Condition node:** `condition` (sandboxed Jinja expression, `{{ }}`
   optional; `condition_expr` still accepted), branches in the YAML keys
   `then` / `else`. Merging back is implicit: the branch is a block, the flow
   continues at step N+1. The condition's result is the last branch result.
   Conditions are **deterministic expressions on step results**, typically
   fields of a structured output (`{{ steps.classify.category == "invoice" }}`),
   not an LLM judgement. The consistency check validates the referenced
   fields against the task's `output_schema` before the run.
3. ✅ **Sub-flow node** `type: flow` with `flow_ref` and a recursion depth limit.
   The loop's `flow_ref` uses it, which fixes the silent `[]` return.
4. **Loop hardening:** ✅ `on_error: fail | continue | collect`; open:
   per-iteration progress events.
5. **Input resolver:** a pure expression such as `{{ steps.x }}` returns the
   native Python object (no text round-trip); `StrictUndefined` makes typos
   fail visibly.
6. ✅ **Declared flow inputs** in the frontmatter (`inputs:` with the same
   fields as a review form, plus a `list` type). Validated when a run starts
   (UI, API, CLI), checked against the steps by the consistency check; the
   run view builds a typed start form, the editor has an inputs card with
   *Declare from steps*.

### M3: Human-in-the-loop and recovery

> Status: items 1, 2 and 4 done; *Retry* exists as resume of a failed run
> (completed steps are replayed). Open: *Edit inputs & retry*, *Skip with
> manual result*. The tool approval gate is done (in the tool executor and job worker, without touching the ReAct orchestrator).

1. **`type: hitl`** with `message` (Jinja), `show` (what to review, e.g.
   `{{ steps.draft }}`) and `form` (text, choice, bool, json fields). The
   executor sets `awaiting_input` and returns; `POST /executions/{id}/input`
   turns the answer into the step result and resumes the run.
2. **Approve/reject** is HITL + condition, no extra node type.
3. **Recovery:** a failing step pauses the run. The UI offers *Retry*,
   *Edit inputs & retry* and *Skip with manual result*, all based on
   `restart_from_step(path, input_overrides)`.
4. **Persistence:** `awaiting_input` is stored like any other run state, so a
   waiting run survives a restart and can be continued from the UI, also when
   it was started by the CLI (see [`roadmap.md`](roadmap.md) §C).
5. ✅ **Tool approval gate:** an optional `requires_approval` per tool (e.g.
   `smtp_send`, `generic_api_request`) or per agent. The call pauses the job
   and shows the arguments in the same HITL panel; approve runs the tool,
   reject returns an error result to the agent. The decision is recorded in
   the run (audit trail).

### M4: Flow frontend (built alongside M1 to M3)

`flow_ui.py` is rewritten. The card design stays.

**Architecture** (same as chat): `FlowsClient` → `FlowRunStore` (state +
pub/sub, like `SessionJobStore`) → render components.

**Views**

1. **Flow library:** flows from `flows/*.md` with description and recent runs.
   *Run* opens the start form generated from `inputs:`.
2. **Hybrid editor (cards ⇄ `.md`)**, modelled on `FrontmatterForm`
   (**status: first version done**: `FrontmatterDocument` core shared with the
   agent card, Run/Edit toggle and "new flow" in the flow view, cards for
   header and steps incl. nested loop steps, agent/task/script selectors,
   inputs editor with "add task variables", up/down/delete, source view in a
   splitter, live validation per card, save/revert. Not yet: drag & drop,
   declared flow `inputs:` (M2), condition/hitl cards (M2/M3)):
   - One card per step, one card for the flow header and inputs.
   - Card fields are selectors wherever possible: agent and task pickers list
     the project's `agents/*.md` and `tasks/*.md`; step type, loop mode, etc.
     are selects.
   - Every card change updates the `.md` file text, and every text edit
     updates the cards. The file view and the card view are always the same
     document.
   - **Comments and formatting are preserved:** edits go through a
     `ruamel.yaml` round-trip document (already a dependency), so edits only
     change the touched nodes. Round-trip tests cover comments, key order,
     quoting and the Markdown body.
   - Reordering steps: up/down buttons first, drag & drop as an optional later
     improvement (both manipulate the same `CommentedSeq`).
   - Nested steps (loop body, condition branches) are indented cards inside
     their parent card.
   - "Open agent" / "Open task" on a card jumps to that file's own editor.
   - Live validation against `FlowConfig` with errors shown on the card.
3. **Run view:**
   - Left: timeline of the steps (same cards, read-only, with status badge
     and duration; loop iterations and branches are collapsible).
   - Right: inspector for the selected step (resolved inputs, output as
     JSON/Markdown, live agent stream for agent steps).
   - The incremental live rendering from `ChatUI._render_live_job` is
     extracted into a reusable `StepStreamView`.
   - Controls: run, pause, resume, cancel, *restart from here* on a step.
4. **HITL panel:** a form appears in the inspector when a run waits for input;
   the sidebar shows a badge for waiting runs.

### M5: Dynamic sub-flows ("LLM as compiler")

1. A planner agent produces a flow document via `response_format`.
2. A sub-flow node takes it: `flow_from: "{{ steps.planner }}"`.
3. **Guardrail in two stages:** schema validation against `FlowConfig`, then a
   policy: allowed step types, agents and tools, max step count, and
   **no `script` steps by default** (a generated script is arbitrary code
   execution).
4. A HITL review shows the generated flow as cards, then it runs
   deterministically.

### Several agents on a plan: what VAF can already do (idea 2026-12-05, after the release)

Hermes Agent (Nous Research) coordinates several named agents on a
durable Kanban board: a planner splits a goal into cards, workers take
them (*todo → running → blocked → done*), a verifier checks, and the
board survives the agents. Three ideas in it: planning apart from doing,
the state outside the agents (durable, visible), and *blocked* as a normal
state, not an error.

Most of it is a flow in VAF today, with nothing new:

| On the board | In VAF |
|---|---|
| a planner splits the goal | an agent step with a JSON list of tasks (kind, description, depends on) |
| a person checks the plan | a `hitl` review with the list editable, read back by a script |
| workers in parallel | a loop over the tasks with `concurrency`, a `decision` step per task routing it to the fitting sub-flow or agent, `on_error: collect` |
| tasks that build on others | waves: a loop per level, a script between them hands each task the results of the ones it names (one loop's items do not see each other's results) |
| a verifier | an agent step after the loop, or one per task |
| blocked | a review step: the run waits (`awaiting_input`), the other items go on |
| durable, visible | flow runs are stored and resume after a restart; the dashboard shows runs and waiting reviews |

What a run cannot do: take up a task found during the work (its steps
are fixed; M5 above), and share a board across runs, where agents leave
cards for each other. That can be tried with what VAF has: **cards as
files**. Folders `board/todo/`, `running/`, `blocked/`, `done/`, a
Markdown file per card; a folder trigger on `todo/` starts a worker flow
per new card, which moves it, works on it and may write new cards into
`todo/`; Trico or a planner flow writes the first ones. Durable (files),
visible (the folder is the board), new tasks during the work (the
trigger). To try first: flows that run at once and move files must not
take a card twice.

Order:

1. An example pack *plan, review, do, check* (a planner flow as above):
   shows what the building blocks can do, no core code. Built on the
   sub-flow library below.
2. The board of card files as an experiment.
3. Only if it holds: a board view and board tools in the core, and M5.

### A library of sub-flows (plan 2026-12-07, after the release)

Small sub-flows first, larger flows out of them. What the Hermes tests
of 2026-12-06/07 showed ([model benchmarks](../reference/model_benchmarks.md#a-planner-flow-against-one-chat-message-2026-12-06)):

- A large flow in one build overran a local builder's context; small
  flows it builds reliably, and the trial tests them thoroughly.
- With a small model the structure wins: `gemma4:12b` in a chat, even
  told the method, did no research and confirmed invented sources; in
  the flow the research was a step of its own and it searched. With a
  strong model the chat is as good and much faster, so the library is
  for small computers and for jobs that recur or must be checkable.
- The faults sat at the hand-overs (empty answers, ids, plans read
  before the review), which a tested sub-flow solves once.

**What makes a library sub-flow**

- One job, declared `inputs` and an `output` whose shape its description
  states (fields, lists), so the builder and the planner can use it from
  `flow_building_blocks` without reading it.
- Checkable: fetching in tool steps, sums and counts in scripts, what a
  person reads as text, JSON only where a script reads it (the rules of
  `flow_authoring`).
- Says what went wrong: a field `hinweise` (what was dropped, not found,
  unchecked) and failed items named, never silently left out.
- Agents of its own with the smallest tool set, and a model per role:
  the step that judges on the larger model, the many short ones on a
  small one; nothing depends on a particular model.
- English prompts (the example rule), the output in the input's language.

**The first sub-flows**

1. `research_with_sources`: a question in, an agent writes search
   queries, a loop of tool steps searches (`websearch`, `openalex_search`,
   `knowledge_search`, `scrape_website` for the best hits), an agent
   summarises from these hits only, a script names every URL that came
   from no search. Out: `{summary, sources: [{title, url}], unsourced,
   hinweise}`. The recipe of *A big job in small steps* in
   [flows](../concepts/flows.md).
2. `compute_figures`: an agent turns the request into quantities and
   formulas as data, a script computes, the result as a table. Out:
   `{table, total, hinweise}`.
3. `draft_text`: facts and purpose in, a writer (`gemma4:26b` measured
   best in German) writes; an empty answer is an error. Out: text.
4. `check_against_goal`: the goal and the results in; scripts count what
   is there and collect the unsourced URLs; an agent judges the rest in
   text (no schema: thinking models answered empty or garbled under one).
   Out: `{missing, unsourced, assessment}`.
5. `extract_tasks`: the meeting extraction of `vaf bench-flow` (one call
   over the whole text), already measured with keys.

**The planner on top** (Hermes Kanban rebuilt): a planner chooses for
each task a kind from the library's list (names and descriptions of the
sub-flows, not fixed in its prompt); the plan in a review, read back by a
script that keeps the ids; waves of loops, each item calling the
sub-flow for its kind (a condition per kind, since a step's `flow` is
fixed) with the results of its prerequisites; `check_against_goal` at
the end; a report as a file. New kinds come with new sub-flows, not with
a new planner.

**Measuring.** Each sub-flow gets a test with a key where one exists
(`extract_tasks` has them; for `research_with_sources` the share of
sourced URLs, for `compute_figures` the totals). The planner flow against
one chat message, with `gemma4:12b` and with a strong model, on the
workshop goal and on a goal of another kind (the heat pump comparison),
as on 2026-12-06/07. A variant option for `vaf bench-flow` (other flows
and keys) is code, so after the feature freeze.

**Where it lives**: an example pack (*library*: the sub-flows, their
agents and tasks, and the planner flow), added with `vaf examples add`,
so projects take what they need and updates reach them. The builder's
skill gets the rule to reuse a sub-flow the building blocks list before
writing the same steps again.

**Order**

1. `research_with_sources` with its URL check, tested on real searches.
2. `compute_figures`, `draft_text`, `check_against_goal`; `extract_tasks`
   moved from the bench into the pack.
3. The planner flow rebuilt on them; the review's ids by script, waves,
   hinweise in the report.
4. Measured against the chat (small and strong model, two goals).
5. Later: more kinds (a coding sub-flow needs tools that run code and
   tests), the library as the allowed blocks of M5, the board of card
   files with a worker flow per card.

### Several small models against one large one (idea 2026-12-06, after the release)

Can several small models, asked side by side, reach what one large
model does? Research says: for finding, often (asking several times
and voting, several models with an aggregator); for judging, the step
that aggregates or checks must itself be strong. Our runs agree: in a
flow `gemma4:e2b` found the tasks of a meeting with the right people, a
small job per step, but could not merge them across parts (corrections,
hand-overs, "nobody"), and one call of a large model beat parts plus
merging while the text fits ([model benchmarks](../reference/model_benchmarks.md#meetings-chat-or-flow)).
On one computer side by side gains little: `OLLAMA_NUM_PARALLEL=2` gave
a factor of 1.8 for short prompts, 1.15 for long ones (the slots share
the memory bandwidth); a second computer gives real parallelism.

The experiment, with `vaf bench-flow` and its keys:

- A: one extraction by a large model (`gemma4:26b`), the reference;
- B: three extractions by a small one (`gemma4:e4b`, other seeds or
  other small models), then a script: what at least two of three found
  (vote), and everything (union);
- C: B with the three on two computers (needs a model host per agent or
  step, see the roadmap's model hosts).

Measured: found, wrong, traps, duplicates, time. Expected: the union
finds more with more duplicates and wrong tasks; the vote is cleaner and
fails the same traps, since all three share the blind spot (a corrected
date, a hand-over). Needs variants of the bench's reference flow in
`bench-flow` (code, so after the feature freeze); the answer also says
what a second computer is worth.

### A planner with small writers (measured 2026-12-10/11)

Does a planner help small models build flows? A copy of *Build a flow*,
built with *Build a flow* itself: a planner splits the flow into
sections with contracts (step ids, what each reads and delivers, which
files it creates), one writer per section writes only its steps, a
script (`assemble`) joins them, then check, corrections and review on
the whole flow. Its latest form also corrects per section (problems
mapped to a section by their step id) and leaves what belongs to no
section to the planner's model. The request was *minutes*; each built
flow then ran on the bench's long meeting (`besprechung_lang.txt`, 29
tasks, parts of 1,500 words), counted with `meeting_score.py`.

| Builder | Build | Design | Long meeting |
|---|---|---|---|
| `qwen3.8:27b` alone, *Build a flow* (fresh project) | 17 min, no round | merging by meaning when there are several parts, review read back strictly, a mail per person | 26 of 29, 2 duplicates (extractor `gemma4:26b`) |
| `qwen3.8:27b` plans, `qwen4` writes | 39 min (plan 22), 3 rounds for an indentation | the same | 25 of 29, 3 duplicates, 6 fragments |
| `inkling-2-small:cloud` plans, `gemma4:e4b` writes | 13 min, no error after the planner's model corrected | merging by text, extractor `gemma4:12b` without thinking | 25 of 29, **17 duplicates** (the closing summary read as new tasks, some under the wrong person) |
| `gemma4:12b` plans and writes | 41 min, one error left | review form of objects, one mail call for all, no "open" list | – |
| `qwen4` plans and writes | 22 min, the global correction by a cloud model | good, but the review read-back fails on an empty field | – |

What it showed:

- **The planner decides the quality; the writers carry it out.** The
  design is fixed in the plan, and a writer may not leave it: a weak
  planner's design is built faithfully, and no correction per section
  can mend it. With the same planner and writer, the content of the
  flow equals that of the strong model alone.
- **For a strong model a plan adds nothing**: the same design in twice
  the time, and new sources of errors (the contract with `assemble`).
  It brings no knowledge into the system, it divides the work.
- **Small writers suffice when the mechanics hold.** `gemma4:e4b` wrote
  correct sections in 30-60 s each, once `assemble` read every section
  with `yaml.safe_load` (any indentation, a JSON array too), took the
  files in any form and named a path given instead of a file; its
  corrections per section went in circles (error A, error B, error A),
  and a correction of the whole flow by `gemma4:e4b` lost functions and
  files, by the planner's model it took 22 s.
- **What remains**: a large planner in the cloud with small local writers
  builds flows a small computer cannot build alone, with errors that
  belong to a section and a context that does not run full while
  writing. Against simply building with the cloud model (*minutes* in 3
  to 7 minutes) the extra mechanics hardly pay; not taken into VAF.

Fixes and rules that came out of it (in VAF, independent of the plan): a
correction that sends only the files it changed keeps the round's flow,
a step after a review that reads the version before it gets a warning,
a full context is reported as such, the builders have 96k, and the
skill `flow_authoring` splits a line before stripping its fields, keeps
incomplete items in an extraction and gives the step that judges the
largest model with thinking also in a loop.

---

### The review as a source for sharpening prompts (idea 2026-12-11, after the release)

The builder builds the mechanics; the prompts a person sharpens, with
knowledge of the domain ([flows](../concepts/flows.md#build-a-flow)).
The best source for that is the review: what the person adds or corrects
there is the gap in a prompt (two tasks nobody took on, added by hand,
where the extraction's task says nothing about tasks without a person).
After a run VAF could put that next to the step that produced the list:
"added in the review: 2 lines without a person; corrected: 3 dates",
with a link to the task's prompt. A hint only, never a change of the
prompt by VAF: the prompt stays in the person's hand. Needs a comparison
of the shown and the answered field (both are in the run record) and the
step a review's default came from (the check knows it, `review_reads`).

### A step retried with the check's error (idea 2026-12-13, after the release)

A constraint the flow must keep ("only invoices over X, no drafts") works
best as data a script checks, not as a sentence a model carries along:
the flow's inputs (`amount_gt`, `exclude_status`) and a script step after
the agent step that reconciles its output with the source: every input id
back as kept or dropped, a dropped one with a reason from a fixed list, no
new ids, amount and status as in the source record, an empty result from a
non-empty input a failure. No model in the check, so the check cannot
drift. VAF can do that today; a failed check fails the run, with the
script's message in the run record (idea from a reader of the first
pre-release post).

What is missing: running only that agent step again, with the check's
message passed to it ("3 ids missing: 17, 22, 40; 2 drafts kept"), up to
a few times, instead of *Retry at this step* by hand without the reason.
A step option along the lines of `check: <script step>, retries: 2`; the
run record shows each try and the message it got. Open: whether the
retried step gets its old answer too (cheaper to correct, but it may keep
its mistake), and what the check returns (a list of problems the script
writes, not an exception text).

### Condition and HITL — done

- **Condition step** (`type: condition`, `condition`, `then`, `else`): a
  deterministic expression on earlier results; undefined names fail the step.
  Branch steps run in the same session with paths `route.then.send`; the
  condition's result is the last result of the branch that ran.
- **HITL step** (`type: hitl`, `message`, `show`, `form` with text,
  textarea, number, bool and choice fields): the run stops with
  `awaiting_input`; the rendered request is stored in the step state;
  `POST /executions/{id}/input` validates the answer against the form,
  stores it as the step result and continues.
- **Replay:** completed steps are never executed twice. Resuming (after a
  failure, a pause or an answer) re-enters loops and branches, but only
  unfinished steps do real work. In loops, the other iterations keep running
  while one waits for input.
- **Resolver:** pure expressions keep native values, `StrictUndefined`, dict
  keys win over dict methods (`steps.x.items` is the field).
- **Check:** conditions, both branches and HITL fields (form fields are the
  step's result fields).
- **UI:** editor cards for both types (branch lists, form editor); the run
  view shows the chosen branch and a form for waiting steps.
- Example: `templates/project_template/flows/example_review.md`.

### Feedback round 1 (after first test of the branch) — done

- **Sessions:** the run view has a session selector ("new session per run"
  by default, an existing session, or a new named one). Picking an earlier
  run selects its session. `session_history: true` in the flow (or per agent
  step) lets agents see the session's chat history, including earlier runs
  in the same session; default is isolated.
- **Inline scripts** are edited inside their script node (the ```python
  block that defines the function), plus an "Inline Python scripts" card for
  all blocks; a node whose function does not exist offers to create it.
- **Inspector:** agent and task buttons on step cards (run and edit mode)
  open the file in the right panel; new task inspector.
- **Typo safety:** agent/task selectors only accept existing files; a
  reference picker next to input values offers flow inputs, earlier steps in
  scope and loop variables.
- **Ordering:** up/down buttons in each card header (drag & drop still open).

---

### Variable mapping safety — done

Mapping variables is the biggest pitfall of flows, and mistakes used to
surface only at runtime (tasks render with StrictUndefined, inline scripts
are called with fn(**inputs)), after earlier steps already spent LLM time.

- Backend consistency check (`flow_check_service.py`, since 2026-11-27 with
  `flow_draft.py`, `trigger_check.py`; `POST /flows/check`):
  task variables and prompt variables mapped, unused inputs, inline function
  parameters, `steps.<id>` only to earlier steps in scope,
  `steps.<id>.<field>` against the task's output_schema, flow inputs and
  loop variables, Jinja syntax.
- Starting a run checks first and refuses on errors (dialog lists them,
  "Run anyway" possible); nothing is sent to the model before.
- Editor: live check results on the cards (errors/warnings); selecting a
  task maps its input_variables as flow inputs right away (so the run form
  shows the fields); the reference picker offers output_schema fields of
  earlier steps.

---

## 5. Documentation workstream

Docs are written **from the user to the developer**: every page starts with a
bold, concrete "what is this and what does it do for me", and only then goes
into configuration and internals.

Proposed structure:

```text
docs/
├── README.md                 # Entry point: what VAF is, who it is for, 5-minute tour
├── getting-started.md        # Install, Ollama, first project, first chat
├── concepts/                 # User perspective, one page per building block
│   ├── projects.md
│   ├── agents.md
│   ├── tasks.md
│   ├── skills.md
│   ├── tools.md
│   ├── knowledge.md          # RAG
│   └── flows.md              # With the example flows as walkthroughs
├── guides/                   # Task-oriented recipes ("process incoming invoices by email")
├── reference/                # Complete field reference for agent/task/flow frontmatter
├── developer/                # Architecture and extension points
│   ├── architecture.md       # Backend/frontend in one process, API boundary, schemas/
│   ├── react-orchestrator.md
│   ├── jobs-and-streaming.md # Job lifecycle, SSE contract, SessionJobStore
│   ├── flow-engine.md        # Executor, handlers, run state, writing a new node type
│   └── writing-tools.md      # @ollama_tool, ToolResult, context parameters
└── plans/                    # Roadmaps like this one
```

Page template:

1. **One-sentence pitch** + a screenshot or a minimal example
2. **When to use it** (and when not)
3. **Walkthrough** with an example from `templates/project_template`
4. **Reference** (fields, options, defaults)
5. **Under the hood** (developer section: modules, extension points)

Related clean-up: `README.md` still describes a Streamlit frontend (it is
NiceGUI) and is wrapped in a stray ```` ```markdown ```` fence.

Docs are written with the code they describe: `concepts/flows.md`,
`reference/flow.md` and `developer/flow-engine.md` belong to M1–M4; the other
pages follow the review of the remaining components.

---

## 6. Review and test backlog (outside flows)

Moved to [`roadmap.md`](roadmap.md) (workstreams B and E). Flow-specific
open items:

- ✅ `render_message_step` understands `thinking_live` itself; chat and
  flows share `LiveStepsView`.
- Cancellation only takes effect between orchestrator `yield`s (accepted:
  Ollama calls cannot be interrupted and tool calls are short).

---

## 7. Suggested order

1. ✅ M1 together with the run view of M4.
2. ✅ Hybrid editor (M4), feedback round 1, variable mapping safety.
3. ✅ Condition, HITL, resolver fixes, replay.
4. ✅ M2 rest → declared flow inputs (start form), sub-flow, loop `on_error`.
5. M3 rest → edit inputs & retry, skip with manual result (✅ tool approval gate done).
6. M5 → dynamic sub-flows.

How this fits with the CLI, dashboard and the rest: see the order in
[`roadmap.md`](roadmap.md) §4.
