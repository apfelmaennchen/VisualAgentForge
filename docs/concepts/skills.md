# Skills

**A skill is a written procedure an agent loads when a task needs it: how
to write the weekly report, how to query the weather API, how to handle
large spreadsheets. You write it once; every agent that lists it can use
it.**

```text
skills/
└── weekly_report/
    ├── SKILL.md          # frontmatter + instructions
    └── template.md       # optional files the skill refers to
```

```markdown
---
name: weekly_report
description: >-
  Writes the weekly client report from the time sheet. Load it when the
  user asks for a weekly report or a client status summary.
version: "1.0.0"
tags: [reporting]
tools: [analyze_tabular_file]
---
# Weekly report

1. Read the time sheet with `analyze_tabular_file` …
```

## When to use it

- A procedure you would otherwise repeat in every prompt or agent: a
  report format, the steps for an API, house rules for mails.
- Several agents need the same know-how.
- For one agent's personality and general rules, use its own prompt
  (`agents/*.md`) instead.

## How agents use skills

An agent's `skills:` list (or `["*"]` for all) decides which skills it
may use. It sees only their names and descriptions and loads a skill's
instructions with `load_skill_profile` when a task needs them, the skill's
files with `load_skill_resource`. So the **description** decides whether a
skill is used: say what it does *and when to load it*.

A skill can also be the way to another agent: `agents: [email_manager]` in
its frontmatter lets agents with the skill hand work to that agent with
`run_sub_agent`, and only with such a skill (see
[agents](agents.md#delegation-no-sub-agent-without-a-skill)).

The list of skills goes where the agent's prompt has `{{ formatted_skills }}`;
a prompt without it gets the list appended at the end.

**Preload skills** (checkbox in the agent inspector, `preload_skills: true`
in the agent file) puts the instructions of all the agent's skills into its
system prompt, so the agent need not load them — reliable also with small
models that skip `load_skill_profile`. Meant for special agents with one or
two skills: it costs tokens in every call, and it needs a list of skills
(not `["*"]`, then it is ignored). The skills' files are still read with
`load_skill_resource`.

A Markdown file longer than about 4,000 tokens comes as its **outline**:
its headings, each with its size, and the text before the first one. The
agent then loads the section it needs (`section`: a heading, or a part of
one that only one heading has); a section that is still too long comes as
its own outline. A long file without headings is refused: give it some.
That keeps a 32k context free for the agent's prompt and the conversation:
the page on flows alone has about 16,000 tokens.

Skills may be grouped in folders too (`skills/arbeitszeugnis/zeugnis_leistung/SKILL.md`):
a skill is found by its name, wherever its folder is.

### In a longer conversation

A skill loaded with `load_skill_profile` stays in the agent's context for
the answer that loaded it and the next turn (a follow-up like "now send
it" still has it). In turns before that, its instructions are left out
and the model sees a note to load the skill again when it needs it. A
long chat so does not carry every skill it ever used, and the agent never
works from half a procedure. Preloaded skills are part of the system
prompt and stay in every call.

### A slim agent with a handful of skills

Small models do best with a short system prompt and one skill at a time,
not one long prompt that covers everything. The template's
`email_manager` shows the pattern: a prompt of a few rules, the mail
tools, and four skills it loads per job: `email_search` (find and read),
`email_triage` (sort, flag, move, delete), `email_replies` (write and
send) and `email_attachments` (save and read attachments). Tasks then
aim it at one job with a fixed result: `inbox_digest` (Markdown),
`draft_reply` and `sort_suggestions` (JSON, nothing sent or moved; a flow
can show them in a review step and act after approval).

### Small skills and a flow for a local model: Arbeitszeugnis

German employment references (Arbeitszeugnis, Zwischenzeugnis) are written
in a coded language: the grade is in small words ("stets", "vollsten") and
in what is left out. Checking one needs a lot of knowledge, too much for
one prompt of a local model. The template splits it into small skills of
about 1,000-1,500 tokens each, loaded one at a time:

| Skill | For |
|---|---|
| `arbeitszeugnis` | Entry point: which skill for which step, rules for all |
| `zeugnis_leistung` | Performance: overall formula, willingness, knowledge, working style, results, leadership; phrases per grade |
| `zeugnis_verhalten` | Behaviour, reason for leaving, closing formula |
| `zeugnis_warnsignale` | Hidden criticism: omissions, weakening words, code phrases, each with how sure the reading is |
| `zeugnis_form` | A checklist: kind of reference, required parts, tense, what must not be in it, what to check on the original; the legal basics (claims, deadlines, paper or electronic with consent) in `references/recht.md` |
| `zeugnis_redaktion` | Revising the whole text without touching the grades: to an Endzeugnis, spelling and form, a word limit, free notes (e.g. tighten the company description) |
| `zeugnis_schreiben` | Writing at a target grade, or bringing sentences to one in either direction, with a complete example (`references/beispiel.md`) |

The agent `zeugnis_pruefer` has them all and loads the one a job needs
(`load_skill_profile`), plus `analyze_pdf_file` and `ocr_image_file` to
read a reference given as PDF or image. In the chat it works through the
steps one after the other. The writing steps of the flows (a sentence to a
target grade, a section revised) run on a second agent, `zeugnis_schreiber`
(only `zeugnis_schreiben` and `zeugnis_redaktion`), so they can get a larger
model than the checks: if a fast model writes poorly, set e.g.
`llama3.3:70b` there (with a draft model for speculative decoding,
`draft_num_predict: 4`); the checks stay fast, and the large model only runs
where it pays off. The flows do all checks first and all writing after, so
a run switches models once or twice, not back and forth.

The flow **Arbeitszeugnis prüfen** (`arbeitszeugnis_pruefen`) does it more
reliably, sentence by sentence, in the sub-flow **Arbeitszeugnis – prüfen
(Sätze)** (`zeugnis_pruefen`, also runs alone): `split_text` cuts the
reference into sentences, the model labels each with its area (overall
formula, knowledge, behaviour, closing … or none) without grading, and
each graded sentence gets one small call (`zeugnis_satz_bewerten`, one
skill, a whole grade 1-6); the overall formula is graded by a rule in
code. Two more agent steps read the whole text for warning signs and form.
A short script computes the overall grade (overall formula and behaviour
counted twice, the closing and the reason for leaving not) and names what
is missing (areas, superiors/colleagues/customers in the behaviour, regret,
thanks or wishes in the closing) and sub-grades two grades off the overall
formula. In the test set (172 sentences, gemma4:26b) the agent graded 81 %
of sentences exactly and 98 % within one grade, the decision model 65 % and
94 %, the rule for the overall formula 100 %. You read the findings in a review
step, shown as tables without any formatting code,
and can have the sentences brought to a target grade (1-5) with notes of
your own in a free-text field (button *Zeugnis anpassen*; *Fertig* ends
with the findings). That works for employees and employers
alike: sentences below the target are lifted, sentences above it are
lowered (plainly and truthfully, no code phrases), the rest stays. The
sub-flow **Arbeitszeugnis – anpassen** (`zeugnis_anpassen`) does it
sentence by sentence: `split_text` cuts the reference into sentences, a
short script finds the whole sentence of each graded quote whose grade is
not the target and decides lift or lower (not the model), and each
sentence gets one small call (`zeugnis_satz_anpassen`) that writes only
the new sentence; a missing closing gets one too. The model copies nothing,
so every change is found in the text; `apply_text_edits` builds them in
word for word (no model touches the other sentences), and the last review
names any sentence the model gave no answer for. The draft is shown in a
text field: what you take over is the run's result.

**Revising the whole text:** what a single-sentence change cannot do
(turning a Zwischenzeugnis into an Endzeugnis, fixing spelling and form,
keeping to a word limit such as two pages, about 800-900 words) you tick
in the review; anything else, such as tightening the company description,
goes into the free-text *Hinweise*. Only then the sub-flow **Arbeitszeugnis
– redigieren** (`zeugnis_redigieren`, also runs alone) revises the draft
section by section, as reference generators do: `split_text` cuts it into
paragraphs (lines for PDF text), the model labels each one (introduction,
company, tasks, performance …) without writing, a short script joins them
into sections and, with a word limit, gives the company description and
then the tasks a target length, and each section gets one small call with
only its own jobs (an Endzeugnis's closing is written anew in the target
grade); a section without a job stays as it was, and `merge_texts` puts
them together. Spelling is not one of these jobs: with *Rechtschreibung
und Form korrigieren* the flow **Text korrigieren** runs afterwards on the
finished text (agent `lektor`, one paragraph per call, no tools, no
thinking). The grading wordings (the new ones and the graded quotes
left as they were) go along as protected. The tool `compare_texts` then shows every changed sentence before and after,
counts the words and warns when a protected wording is no longer in the
text word for word ("Bewertung verändert?"; with an Endzeugnis that can be
just the tense). A model rewrites text here, one section at a time,
so the check is there for you to see each change. Paste
the text or name a PDF in the work folder or `knowledge/`.

**Sorting first with a decision model:** *Bewertung der Sätze* →
*Decision vorsortieren* lets a decision step (System One, e.g. `nimble`;
see [flows](flows.md#decisions-decision)) grade every performance and
behaviour sentence first, in a fraction of a second, as a score on six
levels with probabilities. From the *Schwelle* (its confidence, default
0.8) its grade stands; below it the agent grades the sentence. In the test
set that was as accurate as the agent alone (79 % / 97 %) with half the
agent calls, because the decision model is unsure exactly where it errs.
The column `von` says who gave each grade (Regel, Agent, Decision). Off by
default, because it needs Ollama 0.35+ and the decision model; a sentence
it could not grade is named in the hints. Off by default, because it needs Ollama 0.35+ and the decision
model.

**Measuring it: Arbeitszeugnis – Testsatz messen** (`zeugnis_testsatz`)
grades sentences whose grade a source fixed (a CSV in `knowledge/` with
the columns `bereich;note;satz`), each with the decision model in a
fraction of a second and, if ticked, with the agent as in the check (about
15 s each with gemma4:26b), and counts per method and per area: hits, at
most one grade off, too good, too strict, and the sentences that differ.
Per confidence band it shows how often the decision model hits (and the
agent on the same sentences), and with the agent per threshold what
sorting first would give and how many sentences would go to the agent:
the table to pick the *Schwelle* of the check for your models. The example file
`examples/zeugnis_testsatz.csv` in the workbench has 16 sentences from the
skills' tables; guidebooks with a few hundred graded sentences make a
real test set (keep their lists in your project, they are their authors'
work). So a change to a skill or to the decision criteria is measured,
not guessed. A first run over about 200 guidebook sentences: the decision
model with one set of criteria for all areas hit 59 % exactly and 91 %
within one grade, in seconds; it pulls grades towards the middle (1 read
as 2, 4 and 5 as 3) and missed the overall formula most (9 of 20), a fixed
phrase that the script `scripts/zeugnis_gesamtformel.py` reads by rule
(20 of 20). *Arbeitszeugnis prüfen* takes the formula's grade from that
script; where the model said otherwise, the reason shows it.

The phrase tables are common practice, not a court's grading table, and
the skills say so; it is help, not legal advice. References are personal
data: with a local model they stay on your computer. All of it is the
example pack `arbeitszeugnis` (`vaf examples add arbeitszeugnis`; `vaf
examples update arbeitszeugnis` brings newer versions and keeps the files
you changed).

In the agent inspector, the 🧩 button in the *Skills* field opens the
**skill picker**: project skills and built-in ones with description, tags,
the tools they use and the start of their instructions.

VAF ships built-in skills: `vaf_help` (answers questions about VAF from
this documentation), `skill_authoring` (how to write a skill),
`task_authoring` (how to write a task, see [tasks](tasks.md)),
`agent_authoring` (how to write an agent, see [agents](agents.md)),
`flow_authoring` (how to write a flow, see
[flows](flows.md#writing-flows-with-the-assistant)) and `run_flows` (how Trico starts flows). A
project skill with the same name replaces a built-in one.

## Walkthrough: writing a skill with an assistant

1. Open **Skills** in the sidebar. The built-in agent `vaf_builder` is the
   assistant that writes agents, tasks, skills and flows (it preloads
   `agent_authoring`, `task_authoring`, `skill_authoring`,
   `flow_authoring` and `vaf_help`).
   It uses the default model; to change that, save it with another model
   in the inspector (that makes a project copy, see
   [agents](agents.md#built-in-agents)), or create your own builder agents. The view starts in **Edit** (Run / Edit on the left,
   like in Flows): the *Builder* selector (◉ opens it in the inspector, ⊕
   creates one) holds `vaf_builder` unless you choose another agent.
   **Run** tries the skill: the chat talks to an *Agent* that uses it
   (`vaf_default` by default, which may use all skills).
2. **+** in the *Skill* selector creates a new skill (nothing is written
   yet), or choose an existing one. Each skill has its own chat session
   (`skill-<name>`), so you can continue improving it later.
3. Describe what the skill should do. The assistant answers with the
   complete SKILL.md.
4. **→ Skill inspector** under the answer takes it into the inspector on
   the right. It **replaces** the inspector's content completely; nothing
   is saved yet. Check it there: name, description, tags, the tools it
   uses (🛠 opens the tool picker; tools VAF does not have are named in a
   warning), and the text.
5. **Save** writes `skills/<name>/SKILL.md`. To see what changed, use git.
6. For a review or the next round, tick **Include SKILL.md** in the input
   bar: the message then carries the skill as it is in the inspector,
   unsaved edits included. The box unticks itself after sending (the chat
   history keeps the text). It is there in Edit only; in Run the agent
   trying the skill does not get it pasted in.

The button appears under every chat answer that contains a SKILL.md, also
in the Workbench. A built-in skill opened in the inspector is saved as a
project copy, which then replaces it.

The assistant cannot write files itself: tools only write into the
session's work folder and `knowledge/`, never into `skills/`, `agents/` or
`flows/`. What becomes a skill is decided by you, with *Save*.

## Under the hood

- Loading and lookup: `backend/core/skill_loader.py` (built-in skills in
  `builtin_skills/`); the tools in `backend/forge/tools/library/skill_loader_tool.py`.
- API: `GET /api/v1/skills` (summaries, `schemas/skills.py`),
  `GET /api/v1/skills/{name}/file` (the SKILL.md as text, exact names
  only); saving through `PUT /api/v1/files/skills/<name>/SKILL.md`.
- UI: `frontend/components/skills_ui.py` (the view, the Workbench chat
  with `fixed=True`), `skill_inspector.py` (inspector, finding a SKILL.md
  in an answer), `skill_picker.py`; the agent template
  `builtin_agents/vaf_builder.md`, `frontend/components/builder.py`.
- Tests: `tests/test_skill_inspector.py`, `tests/test_tool_picker.py`,
  `tests/test_vaf_help_skill.py`.
