# Build a flow with small models: what we learned

**A word first.** What follows are observations from real runs on one
machine (a Ryzen AI Max 385 with 64 GB, Ollama, models of 2 to 31B), not
statistics: often one run per setting, sometimes two or three, and runs
of the same setting vary. Every statement hangs on a run record you
could open. We kept the variation in sight rather than smoothing it
("once 27, once 25, a different task missing each time"), and where more
runs come, they are added, not swapped in. The aim was not a benchmark
but what someone meets who uses local models for real work: a meeting
transcript, a folder of documents, a list of sources.

Two things we took from it at the start. "The AI builds it all for you"
is not what local models do, and the ready-made tools on the market meet
the same limits; what helps is a builder that is checked. The most
useful part of *Build a flow* turned out not to be the model but VAF's
check around it: it knows every tool's arguments and result fields,
every agent's model and context, what a review returns and who reads
it, and it says so before anything runs, with a trial run on example
data after that. A model's draft that passes it can still be weak; one
that fails it never reaches a run. That check is what makes a 27B
builder usable, and it is not something one gets elsewhere.

October 29 to November 1, 2026: *Build a flow* (`vaf_build_flow`, built
in) was tried on three real requests with local models of 12 to 31B, and
every failure changed VAF a little. This page keeps the story: what went
wrong, what it taught, what changed. The runs themselves, with times and
models, are in [the test plan](test_plan.md) (sections 37 to 50, the
requests in section 44). A second story, November 2 to 6, measured
which models build and asked when a flow beats a chat
([below](#a-second-story-tasks-from-a-meeting-november-2-to-6); the
numbers in [model benchmarks](../reference/model_benchmarks.md)).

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
- `vaf_flow_reviewer` ran with `think: false`: 38 seconds instead of ten
  minutes. Later runs showed it was worse after all: qwen3.8:27b raised
  wrong concerns without thinking; with `think: low` (about two minutes)
  fewer and right ones, so the agent thinks with `low` since 2026-11-27.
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

## A second story: tasks from a meeting (November 2 to 6)

Five models built two flows overnight with `vaf bench-build`, and one
request became a challenge: tasks from a meeting transcript, with traps
the request does not spell out. What it taught is less about building
than about **when a flow is worth it**.

### Which model builds: measured

Every build ended with 0 errors and a trial that ran; reading the flows
showed the difference. `qwen3.8:27b` built every flow right (seven of
seven, with and without an example to copy); the fast mixtures of experts
(`qwen3.6:35b`, `gpt-oss:20b`) and the models without thinking
(`devstral-small-2`, `granite4.2:30b` with `think: false`) built flows
that pass the check and do not do the job. Each failure became a check:
a review answer no step reads, a script that runs nothing, a frontmatter
closed too early, an empty answer, an agent named and never written. The
first start now offers sizes, and *Large* gives the builder `qwen3.8:27b`
of its own (`VAF_BUILDER_MODEL`).

### The challenge

"Aus einem Transkript alle Aufgaben herausziehen, wer, was, bis wann;
Doppeltes einmal; mir die Liste zur Prüfung zeigen; pro Person einen
Mail-Entwurf; Aufgaben ohne Verantwortlichen in eine Liste *offen*." A
made-up meeting of 775 words holds the traps: one task said three ways,
two nobody takes on, things that are no task.

The first lesson came before any model: **a flow could not read a text
file**. PDFs, tables and images had a tool, a `.txt` none. The tool
`read_file` came from it, sharing the knowledge base's conversion (Word,
PowerPoint, OpenDocument too).

`qwen3.8:27b` built it right at the first draft, in ten minutes: parts of
up to 1,500 words (`max_words`), an agent per part, a second agent
merging, the review as an editable list with a condition, an agent
reading the edited list back, a script grouping by person. `gemma4:26b`
built the same shape, but split by paragraph: "Ben: Mache ich" alone
says nothing.

### A change request, and a check that got in the way

Run on four models, the flow showed one mistake again and again: the two
tasks nobody took on were dropped or given to Clara, who chaired. The
change request was two sentences, "a task nobody takes on has no `who`;
chairing or summing up does not make one responsible". `qwen3.8`
answered with the changed task alone, as asked, and **our check** asked
for a flow file and took the flow it was changing (file `minutes.md`,
name `besprechung_aufgaben`) for another flow using the task: a copy
`_v2` demanded, two corrections rewrote the flow, 16 minutes. Fixed, the
same request took one round and 3 minutes; `gemma4:26b` then kept both
open tasks apart (before: none). The next sentence ("responsible is who
says *I will*, not who needs it") went in by hand: when you know where a
line belongs, the builder is the slow way.

### Flow against chat

The honest part. The same request as one chat message, the transcript
pasted:

| | Short meeting (775 words) | Long meeting (3,900 words, 29 tasks) |
|---|---|---|
| `gemma4:12b`, chat | 12 of 13, all right, 29 s | 23 of 29, clean, 25 s |
| `gemma4:12b`, flow | 12 of 13, one person wrong, 51 s | **26 of 29**, four duplicates, 2 min 22 s |
| `gemma4:26b`, chat | | **27 of 29, nothing wrong**, 32 s |
| `gemma4:26b`, flow in one part | | 25 of 29, nothing wrong, 2 min 21 s |
| `gemma4:e2b`, chat | unusable | about 25, as much wrong |
| `gemma4:e2b`, flow | 10 of 13, every person right | breaks down, at any part size |

- A short text needs no flow: a chat with a mid-sized model does as
  well. (That `gemma4:e2b` needs the flow for it is true, and nobody
  would run it that way.)
- For `gemma4:12b`, **the flow pays off with length**: its parts find
  more (five of the six tasks the meeting's own summary leaves out), and
  the review takes the four duplicates.
- A model that holds the whole meeting (`gemma4:26b`) needs no parts:
  one part, and the flow keeps what a chat lacks, the review the mails
  follow and the same form every time.
- **Merging is the weak step.** What crosses parts, a date corrected in
  a later part, a task handed to someone else, an open task someone takes
  on at the end, is where small models fail, and a bigger model for the
  merging did not help: a wrong person from the extraction ("Ich kläre
  das Budget", given to the last name said) cannot be repaired later.

### What we take from this one

- **Measure the flow against a chat**, not only against other flows. A
  flow earns its place by what a chat cannot do: a review that counts,
  the same form, the next meeting with one click, a text longer than one
  look holds.
- **A mistake is fixed where it is made**: the extraction, not the
  merging.
- **The check must not punish what was asked.** A false report cost 16
  minutes and a rewritten flow.
- **The builder for the open question, the hand for the known line.**

### Next: two passes

What crosses parts is known only at the end of the text: like a compiler
that cannot resolve a forward reference in its first pass. A second pass
would carry it:

1. **Pass 1, per part, as now**, and beside the tasks a second list:
   *changes*, each with its place in the text: "the backup test is now
   the 27th", "Emil takes over the estimate", "Emil takes on the Christmas
   party". A small model can see these in its part; it cannot apply them
   to a task in another part.
2. **Pass 2, by code**: a script applies the changes in the order they
   were said, to the merged list (date, person, open → taken). What code
   can do, code does; the model only says what changed.

A meeting's summary at its end is then just more changes, and a
correction said in the summary wins because it comes last. Worth trying
with `gemma4:12b` and `gemma4:e2b` on the long meeting.

Asked in a person's words ("ein zweiter Durchlauf … gleicht nochmals
gegen die Aufgabenliste ab und ändert Einträge bei Widerspruch; was
später gesagt wird, gilt"), without saying who changes what, `qwen3.8`
built it that way by itself, in one round (12 minutes, 0 errors): its
thinking noted that a loop's iterations cannot pass a list on to each
other, so a loop `reconcile` has a new task report changes per part
(the entry's position, only the fields that change, and tasks the list
lacks), and a script `apply_changes` writes them in the order of the
parts. Left open: a change cannot make a task open again or drop it (an
empty value is skipped), the positions are counted in a JSON list rather
than shown as numbers, and a task the list has in other words may come
back as new.

Run (after saving it: the first runs started the old file, and the
editor now offers *Save* when you leave it), it made things worse. With
`gemma4:12b` the backup test got its 27th, and the list broke: the
second pass reported entries it had not changed, with positions one off
("index 10" for the 9th entry), and the script wrote them in, so the
offer went to Ben, staging to Anna, the flyer draft and the reference
list swapped; `new_tasks` brought back four tasks the list had in other
words, and one that was done. `gemma4:e2b` doubled whole entries. The
idea holds, the hand-over between model and script does not: a model
names a change, **code must check it** before writing it (does the entry
it names say what the model says it said? does the value really
change? is the "new" task really new?).

### The second pass, checked by code, and a chat that thinks

The next request said what code must check: the list goes to the agent
numbered ("7. Ben – Backup-Test – 20. November"), a change names the
number and the entry's old text, the script writes it only when both
match and a value really changes, a new task only when no similar one is
listed, and what it leaves out the review shows as "nicht eingetragen".

**The builder ran out of room first.** Its draft broke off in the middle
of the flow's frontmatter: 18,400 tokens in and 14,367 out, most of it
thinking, filled the 32k context. The check said only "no flow file", and
the correction, which saw nothing but the cut-off draft, wrote the rest
anew: the review lost its buttons, steps got new names. Three changes
came of it: `vaf_builder` runs with `num_ctx: 65536` (it runs seldom and
alone, a reload costs little); the check says when an answer ends inside
its code block; a correction gets the flow being changed and keeps what
the request does not touch. Built again with 64k: 0 errors in one round,
10 minutes, everything else kept. (The same run would have fitted 32k
this time, with 2,900 tokens to spare: how long a model thinks varies.)
One thing still needed a hand: the numbered list came from the merging
agent's text, the check from the script's list; a script step
`numbered` makes both the same.

**Run on the long meeting, the checks worked and were not enough.** With
`gemma4:12b` (3 min 19 s) the script turned down about ten "changes"
that only restated an entry and the new tasks that were copies; the move
date came in as the one real find (27 of 29). But the last part is
Clara's summary, and the agent read it as corrections: Ben's estimate
"for Anna" became Anna's, Ben's reading moved from Monday to Tuesday.
Number and old text matched, the value changed: no code can see that
"Anna" is wrong. And four tasks came back in other words ("Backup-Test"
beside "Test mit den Backups …", "Messestand buchen" beside
"Standbuchung"): comparing words does not tell a paraphrase.

**Then the plain way, one chat message with thinking on**, the whole
transcript (about 6,000 tokens, a quarter of 32k):

| | Time | Found (of 29) | Wrong | Mails |
|---|---|---|---|---|
| `gemma4:e2b` | 23 s | about 24 (the offer to Krume missing, said three times) | 5 | each to the whole team |
| `gemma4:12b` | 1 min 5 s | 26 | 0 | one per person |
| `gemma4:31b` | 2 min 41 s | **28** | 0 | one per person, the holidays in each |

The model sees the summary and the turns it corrects at once: what the
parts lost, and no merging gave back. With thinking, `gemma4:12b` in one
call equals the flow's parts (26) without their duplicates; `gemma4:31b`
misses only a side remark ("Die genaue Zahl schicke ich dir").

So the two-pass flow, which cost an afternoon, has no edge over a chat
in finding tasks. What a flow adds stays the same: a review before
anything goes on, mails only for what was released, nothing sent, the
same form every meeting. The skill `flow_authoring` now says it: a text
whose judgment depends on all of it goes whole to one agent with
thinking on while it fits (below half the context, about 8,000 words for
32k); parts only for what does not, like the book and the documents of
the first story. 32k to 64k hold a meeting of one to two hours; for
longer ones, summarizing first and extracting from the summaries is an
idea not yet tried.

### The flow, rebuilt, and a model per step

Asked again in a person's words ("Nach unseren Besprechungen habe ich
ein Transkript … Die Besprechungen dauern meist ein bis zwei Stunden"),
`qwen3.8` built a flow in one round (24 minutes, 26,700 tokens out: 64k
were needed): read, split at 4,000 words (two hours would not fit, it
reasoned; the test meeting is one part), extract, merge, review with
*weiter* / *abbrechen*, read back, a mail per person, nothing sent. It
took `data_extractor` for the extraction, which has `think: false`; the
building blocks did not say so, now they do ("thinking off"), and the
skill has the builder copy such an agent for a judging step.

Run with the model per step chosen by hand: the extraction with thinking
on a big model, everything else on `gemma4:e4b` (the mails two at a time,
`OLLAMA_NUM_PARALLEL=2`): `gemma4:31b` 2 min 48 s and 27 of 29,
`gemma4:26b` about 2 minutes and 25, nothing wrong in either. Thinking
in the wrong steps had cost minutes: reading the list back with 31b and
thinking 2 min 13 s (e4b: 8 s), the mails with 12b and thinking 2 min 20 s.
The flow is then as fast and as good as the best chat (31b, 2 min 41 s,
28) and keeps what the chat lacks. (Details: the model benchmarks page.)

That is what a flow is for: **the right model per step**, a big one only
where the overview counts, small ones in parallel for the many small
pieces, scripts for what needs no judgment. A chat has one model for
everything, and it has to be the big one.

### Built in one go, with the deadlines

The rebuilds in between were uneven: the same request, the same builder,
once parts and merging, once the book recipe (the example lay under
`knowledge/`), once the small model as builder (`VAF_BUILDER_MODEL` had
followed the default model: English tasks, a mail per task, the
schema not kept; and a later build reused those saved tasks, so a weak
build leaves its building blocks behind). What came of it, each from a
run record:

- the building blocks name each agent's model and "thinking off";
- the outline under the result names model and thinking per step, and
  the design checklist asks whether thinking and the largest model sit in
  the judging step and whether a fixed list is written and read back by
  scripts; the design review flagged exactly the weak points from then on;
- the skill `flow_authoring`: a model per step, merging only for parts,
  scripts for fixed formats, the Knowledge recipe only for what does not
  fit, `type: file` for a file the person gives;
- form fields of `type: file` (upload or pick from the workbench, copied
  into the run), since tools read only the run's own files;
- the check: a drafted file no step uses, an input with an empty default
  that is still required.

Then the whole request in a person's words, with the deadlines ("Die
Fristen will ich als echte Daten … Wo eine Frist nicht eindeutig ist …
will ich das sehen … Der Wortlaut soll stehen bleiben") and "Was für
alle gilt, gehört zu jeder Person", built by `qwen3.8:27b` in 18 minutes
with no correction round:

- the transcript as `type: file`, read whole by a new agent
  `transcript_extractor` with thinking (the largest model the project has
  is `gemma4:12b`);
- a script writes the review list ("Name – task – date (Wortlaut: „…")"
  or "unklare Frist („…")"), a script reads it back; "alle" goes into each
  person's mail, "offen" gets none;
- a mail per person in a loop, two at a time, in German; nothing sent;
- the meeting date from the transcript or the start form; the model gives
  each deadline as a date where it is clear, always with its wording.

One flaw: the date input "may stay empty" had `default: ""` without
`required: false`, so the start refused it; fixed by hand, and the check
now reports it.

Run with **`gemma4:12b` extracting** on the three test meetings:

| Transcript | Extraction | Found | Wrong | Deadlines |
|---|---|---|---|---|
| `strategie_meeting.txt` (date in the text) | 1 min 04 s | **7 of 7** | 0 | all as dates, all right (Monday morning → 9 Nov, next Tuesday → 10 Nov, …) |
| `crm_meeting.txt` | 2 min 04 s | 7 of 10 | 0 | "unklare Frist" with the wording (no date given) |
| `besprechung_lang.txt` | 2 min 49 s | **26 of 29** | 0 | "unklare Frist" with the wording (no date given) |

For a 12b model that is a good result: nothing wrong, the traps right
(corrections, hand-overs, the Christmas party taken on at the end, the
conditional plan B found for the first time), as many tasks as a chat
with the same model and thinking, plus the review, a mail per person and
dates for the calendar. Next, in a person's words: when neither the
transcript nor the start form gives the date, ask for it before the
deadlines are worked out; a date said as a date ("27. November") is
always entered.

### The meeting date, in three change requests

Each a short request in a person's words, each ending "Sonst nichts
ändern", each taken over with the rest of the flow untouched:

1. **Ask when it is missing.** `qwen3.8` (23 minutes, one correction for a
   YAML slip) added a script `check_date`, a condition and a review step
   that asks only when neither the transcript nor the start form gives a
   date, and had the extraction always enter dates said as dates. On
   `crm_meeting.txt` it asked, and from the date given every deadline was
   right (next Wednesday, Friday, "bis zum 15.", tonight); 9 of 10 tasks,
   the most yet.
2. **A silent mistake in code.** On `besprechung_lang.txt` it did not
   ask: the script took the first date anywhere in the text, Ben's
   deadline "bis zum 20. November" (which he later moves to the 27th), as
   the meeting date, and all relative deadlines were worked out from it,
   plausible and wrong. The check sees that a script runs and what it
   returns, not whether its logic is right.
3. **Always confirm, and say where it came from.** "Zeig mir das Datum
   der Besprechung vor dem Ausrechnen der Fristen immer zur Bestätigung,
   vorausgefüllt … Ein Datum zählt nur, wenn es als Datum der Besprechung
   dasteht": 13 minutes, no correction. The script now reads only lines
   marked as the date ("Datum:", "Besprechungsdatum" …) and names its
   source (start form, transcript, unknown); one review step always shows
   it prefilled; the condition is gone. Run by hand on the five test
   transcripts the script was right every time. In the run on
   `besprechung_lang.txt` it found nothing ("unbekannt – nirgends
   gefunden"); the date typed as "5.11.2027" (not the asked YYYY-MM-DD)
   the model read anyway, and the deadlines followed: next Friday 12 Nov,
   tomorrow morning 6 Nov, Tuesday 9 Nov, "27. November", "Mitte
   Dezember", even "bis zur Messe" as the end of January from the talk.
   Two borderline ones to fix in the review ("bis Freitag" said on a
   Friday became that day; "Ende der Woche" a Sunday); 25 of 29 tasks,
   nothing wrong.

The lesson of the three: where a mistake can slip through silently, one
click of a person beats a cleverer script. A missing date shows; a wrong
one that looks right does not, unless someone is asked.

Along the way, twice, a build taken over and not saved ran the old flow
for minutes. Unsaved edits now survive leaving the view and reloads, and
starting a run with them asks: *Save and run*, *Run the saved file* or
*Cancel*.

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
- **Try the plain way first.** One call with thinking on a text that fits
  beat parts, merging and a second pass; a flow is for what a chat cannot
  do (review, the same form, many items, texts that do not fit), not for
  doing the same in more steps.
- **A person confirms what could be wrong unseen.** The builder's own
  scripts can be wrong in ways no check sees (a deadline taken for the
  meeting date); a prefilled confirmation costs a click and catches it.
- **A weak build leaves building blocks behind.** Tasks saved from a
  small model's build were reused by the next, stronger one; delete what
  a discarded flow alone used (the delete dialog now offers it).
- **A model per step.** Thinking and the big model in the one step that
  judges, small models (in parallel) for the rest: the meeting flow went
  from 6 minutes to under 3 at the same quality.
- **A long thinking model needs room.** Thinking and a whole flow file
  together filled 32k; the builder runs with 64k.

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
- **Meetings, continued:** the meeting flow rebuilt from a person's
  request with the new skill (does the builder keep the transcript whole?);
  a series of meetings (`serie_2.txt`, `serie_3.txt`) with last week's list
  as input; summarizing first for meetings that do not fit.
- Request C as a flow worth shipping: run it on real searches, how many
  sources survive the filter, how many are useful?
- **Two passes for the minutes flow** ([above](#next-two-passes)): the
  changes a meeting makes to its own tasks found per part, applied by a
  script in the order they were said.
