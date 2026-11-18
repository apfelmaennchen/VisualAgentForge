# Example: Arbeitszeugnis

**An example pack, German only: checking German employment references
(Arbeitszeugnis, Zwischenzeugnis), bringing them to a target grade and
revising them, with a test set to measure the models. It shows small
skills for a local model, a big job in small flow steps, scripts where a
rule is safer than a model, and a decision model sorting first.**

Not part of the release: it is in German only. It stays a hidden example
pack (not in the lists; `vaf examples add arbeitszeugnis` adds it) until example packs can be installed
from outside VAF; then it moves to a repository of its own
([roadmap](../plans/roadmap.md)).

## The skills and the flows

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
und Form korrigieren* the flow **Proofread a text** runs afterwards on the
finished text (agent `proofreader`, one paragraph per call, no tools, no
thinking). The grading wordings (the new ones and the graded quotes
left as they were) go along as protected. The tool `compare_texts` then shows every changed sentence before and after,
counts the words and warns when a protected wording is no longer in the
text word for word ("Bewertung verändert?"; with an Endzeugnis that can be
just the tense). A model rewrites text here, one section at a time,
so the check is there for you to see each change. Paste
the text or name a PDF in the work folder or `knowledge/`.

**Sorting first with a decision model:** *Bewertung der Sätze* →
*Decision vorsortieren* lets a decision step (System One, e.g. `nimble`;
see [flows](../concepts/flows.md#decisions-decision)) grade every performance and
behaviour sentence first, in a fraction of a second, as a score on six
levels with probabilities. From the *Schwelle* (its confidence, default
0.8) its grade stands; below it the agent grades the sentence. In the test
set that was as accurate as the agent alone (79 % / 97 %) with half the
agent calls, because the decision model is unsure exactly where it errs.
The column `von` says who gave each grade (Regel, Agent, Decision). Off by
default, because it needs Ollama 0.35+ and the decision model; a sentence
it could not grade is named in the hints.

**Measuring it: Arbeitszeugnis – Testsatz messen** (`zeugnis_testsatz`)
grades sentences whose grade a source fixed (a CSV in the workbench with
the columns `bereich;note;satz`: uploaded in the start form, or in
`workbench/uploads/` for `vaf flow run … --input datei=uploads/<file>.csv`;
not in `knowledge/`, a file input takes only workbench files), each with the decision model in a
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

## A big job in small steps

*Arbeitszeugnis prüfen* is the larger example of the pattern in
[flows](../concepts/flows.md#a-big-job-in-small-steps): four agent steps
check one aspect each with a small skill, a script step adds them up, a
review step lets you decide what comes next. Its text steps use all four
text tools (`split_text`, `merge_texts`, `apply_text_edits`,
`compare_texts`): no model rewrites what it was not asked to.

The pack keeps its parts in sub-folders
([flows](../concepts/flows.md#keeping-things-together-sub-folders)):

```
agents/arbeitszeugnis/zeugnis_pruefer.md
tasks/arbeitszeugnis/zeugnis_satz_bewerten.md …
flows/arbeitszeugnis/arbeitszeugnis_pruefen.md
skills/arbeitszeugnis/zeugnis_leistung/SKILL.md …
```

## Sorting first, measured

For Arbeitszeugnis sentences (six grades, 157 sentences) `nimble` hit 86 %
at a confidence of 0.9 or more (the agent 87 % on the same sentences) but
about 45 % below 0.7; with a threshold of 0.8 half the sentences went to
the agent and the result matched the agent alone. *Arbeitszeugnis –
Testsatz messen* computes this table for your models; *Arbeitszeugnis
prüfen* takes the threshold as an input (see
[decisions](../concepts/flows.md#decisions-decision)).

Other System One models on 201 sentences (2026-11-16): `nimble` 63 %
exact, 70 sentences at a confidence of 0.9 or more with 86 % right;
`d3:4b` and `d3:9b` 55–57 % exact and 96–97 % within one grade, but
hardly ever a confidence above 0.7, so a threshold sends almost every
sentence to the agent; `tev1:4b` 45 %, too good in half the cases.
`nimble-v3:9b` hit as often as `nimble` (63 %) and was sharper: 79
sentences at 0.9 or more with 94 % right; `clef-flash:9b` 53 %, right in
92 % at 0.7 to 0.9. For sorting first `nimble` stays the default
(`nimble-v3:9b`, its sharper successor, for a threshold of 0.9; licensed
CC BY-NC 4.0, non-commercial use only)
([model benchmarks](../reference/model_benchmarks.md#reranking-the-knowledge-search-2026-11-16)).
