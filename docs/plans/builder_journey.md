# Build a flow with small models: what we learned

October 29 to November 1, 2026: *Build a flow* (`vaf_build_flow`, built
in) was tried on three real requests with local models of 12 to 31B, and
every failure changed VAF a little. This page keeps the story: what went
wrong, what it taught, what changed. The runs themselves, with times and
models, are in [the test plan](test_plan.md) (sections 37 to 50, the
requests in section 44).

The short version: a 27B model does not write the perfect flow, but with a
check, a trial run and a correction round it writes a **usable** one, and
a person makes it good with small change requests. The example flow
*Synthesize documents* came about that way.

## How Build a flow works

| Step | Who | What |
|---|---|---|
| `blocks` | code | the project's agents, tasks, flows and tools, with the tools' result shapes (`data_note`) |
| `draft` | model (`vaf_builder`) | writes the flow (and new task or agent files) from the request |
| `check_1` | code | `check_flow_draft`: schema, references, result fields, a **trial run** with the example inputs, small **repairs** with a hint |
| `round_2`, `round_3` | model | corrects what the check found; nothing else |
| `review` | model (`vaf_flow_reviewer`), optional | answers a design checklist of seven questions: ok, concern, unsure |
| `result` | code | the flow, the trial line, the review's concerns on top |

The idea behind the split: what code can check, code checks. The model
only does what needs a model, and it gets the facts (data notes, the
trial's outcome) instead of guessing them.

## Three requests

Each request names what a model would otherwise guess: the tools, their
fields, "divide and conquer", what may fail. The rest is left to the
builder.

- **A: Summarize a book** (one large document): an executive summary and
  one short summary per chapter.
- **B: Synthesize documents** (several documents, one dossier on a
  question): a sub-flow per document, a dossier from the summaries.
- **C: Collect sources** (find, check, choose, add to Knowledge): search,
  load, filter, rate, a review by you, then `knowledge_add`.

## What went wrong, and what changed

### The model guessed what a tool returns

gemma4:26b looked up the book's path with `knowledge_search` and read
chapters with `knowledge_fetch_context_window`, beyond its limit, then took
`.text` of a result that is text. No error in the check, a failed run.

- Every tool usable in a flow has a `data_note`: the shape of its result
  (`{fields, list: [{fields}]}` or `text: …`), a field that needs an
  argument as `<field> only with <argument>`. A test enforces it.
- The same shape every time; in a flow, an **error instead of a silent cut**
  (a window beyond its limit, more than 100 rows): a flow would go on with
  part of the data unseen.
- The check knows the shapes and reports a field that is not there. The
  review gets them too (`tool_notes`): before, it voiced false concerns
  ("`scrape_website` likely returns a dictionary").

### The same mistakes, again and again

`.items` or `.results` on a loop's result (the loop's result *is* the
list), `on_error: collect` on the tool step instead of the loop, a field of
a script that returns text. Every model, every round.

- The check reports them with the fix in the message; it knows the item
  shape of a loop (its last step's), what a script returns (a list, text,
  dict keys), and the fields used in `{% for %}`.
- Some it **repairs** itself, with a hint in the report: `.results` on a
  list or text, quotes around YAML values with a colon, a missing closing
  `---` of the frontmatter. A repair is shown, never silent.
- Invalid step fields no longer hide the rest of the problems.

### The format broke in places no one looks

A ```` ```python ```` block inside a flow that is itself in a code block
ended the flow; a Markdown table in a review message (`| --- |`) ended the
frontmatter, and the rest of the flow became its documentation.

- The frontmatter ends only at a line `---` alone; code blocks may nest.
- A script the flow names but does not define is an error.

### A check that only reads is not enough

The static check cannot know that `list_files` finds four PDFs, or that a
search query fails.

- The **trial run** runs the flow with the example inputs: read-only tools
  and the inline scripts for real, samples for agents, changing tools and
  reviews. Loops run their first two items (five where failures are
  collected). One line says what ran.
- The first correction that came from real data: qwen3.8:27b added
  `on_error: collect` to a search loop after the trial saw a query fail.
- The trial found bugs of ours too: `websearch` raised when DuckDuckGo
  found nothing (now an empty list); a `textarea` input turned the example
  list into one string.

### Our own false reports cost rounds

The trial reported two paywalls inside an `on_error: collect` loop as
errors: the flow worked as written, and qwen rightly said "the checker is
simply reporting what it observed". A false report is worse than none: the
model "fixes" a working flow.

- Collected failures are counted in the trial line, not reported.
- The correction task says: when the trial cannot find what an example
  value names, the example is wrong; keep the flow.

### The review found little, and slowly

The design review answered "ok" to almost everything, missed a missing
`on_error`, and took 540 to 640 seconds with qwen and thinking on: as long
as the whole build.

- The checklist asks what the runs showed was missed (loops over outside
  data without `on_error`, values that fit, a review before a change).
- `vaf_flow_reviewer` runs with `think: false`: 38 seconds instead of ten
  minutes, no worse.
- Concerns come first in the result; a review with nothing but "ok" says
  little, a concern is worth reading.

## Models, per role

Check which model actually ran before comparing: for a while every review
ran on gemma4:12b (the reviewer is an agent of its own), and a "12b" run
was in fact gemma4:31b-cloud (the project's `vaf_builder` had it).

| Role | What worked | Notes |
|---|---|---|
| Drafting | **qwen3.8:27b** | the most robust designs (titles carried along, `on_error` on every loop, faithful agents); 10 to 20 minutes |
| Drafting | gemma4:26b | faster (6 to 8 minutes), more of the repeated mistakes, gets there in two or three rounds |
| Drafting | gemma4:12b | clean designs, but missed `on_error` |
| Review | **gemma4:26b** | fast; `think: false` for any reviewer |
| Running *Synthesize documents* | gemma4:12b | 7 minutes for four papers, a good dossier |
| Running *Synthesize documents* | **gemma4:26b** (mixture of experts) | under 4 minutes, the better dossier: all four papers cited |

Once Ollama answered a correction with an error 500 ("no user query
found"); *Restart from here* went through. The context was not the cause.

## From a draft to an example

*Synthesize documents* (request B) shows the way from a builder's draft to
a flow worth shipping:

1. **qwen3.8:27b drafted it** from a request of a few lines: `list_files`,
   a script for the paths, a loop with *Summarize a document* per document
   (`on_error: collect`), a script that names failed documents, a faithful
   dossier task. One correction, 0 errors.
2. **Run it for real, read the run record.** 8 minutes, a good dossier,
   but the dossier agent got every document's part-by-part summaries
   (9,707 tokens; fine for 4 PDFs, too much for 15), reference lists were
   summarized, and "open questions" only said which document lacks which
   term.
3. **Fix the parts, not the flow.** *Summarize a document* got
   `with_parts: false` and skips reference lists; `write_dossier` got a
   sharper line on open questions; `combine_summaries` stops spending its
   open questions on "the text does not address the focus".
4. **Ask the builder for the change**: "Call summarize_document with
   with_parts: false … Change nothing else." One round, exactly that
   change. The dossier now gets 70 % fewer tokens and is as good.
5. **Try a bigger executor**: gemma4:26b was faster and better.
6. **Add what code can check, by hand**: a last script checks the dossier
   against the summaries (numbers in none, files that are no source,
   sources never cited); the sources lose a doubled heading.

The flow's documentation says so: designed with *Build a flow*, extended by
hand.

## What we take from it

- **Name what a model would guess.** Tools, fields, divide and conquer,
  what may fail: in the request, or better in the data notes and the skill
  `flow_authoring`, where every request gets them.
- **Contracts beat prompts.** A result shape the check knows prevents a
  mistake in every flow; a rule in a prompt is followed sometimes.
- **What code can check, code checks**: the check, the trial, the
  repairs, a check of the result. A model is asked only what needs one.
- **A false report is worse than none.** It costs a round and teaches the
  model to distrust the check.
- **A draft is a start.** Run it, read the run record, ask for one change
  at a time ("change nothing else"). Small requests come back exact.
- **Measure per role, and know which model ran.** Drafting, reviewing and
  running want different models.
- **Run records make it comparable**: steps, inputs, tokens and times of
  a run, as a file to keep next to the flow.

## Next

- **A tutorial instead of (or next to) the example flows**: the getting
  started guide leads through building *Synthesize documents* with *Build a
  flow*: the request, the check and the trial, reading the run record,
  a change request, the hand-made last step. Then a user has the example
  and knows how to get there. See [the roadmap](roadmap.md#g-docs-and-examples).
- **Experiments: change requests to the builder** instead of by hand: a
  separate step for contradictions and tensions between the sources (a new
  task, a script that adds it to the dossier), and the parts of a
  question in sections of their own. Does the builder keep a change small,
  and does the dossier get better?
- Request C as a flow worth shipping: run it on real searches, how many
  sources survive the filter, how many are useful?
