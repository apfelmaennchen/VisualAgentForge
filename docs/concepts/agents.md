# Agents

**An agent is a model with a job: its system prompt, the tools it may use,
the skills it may load and how many tool calls it may make per answer.
Chats, tasks and flow steps all run on an agent.**

```markdown
---
name: "mail_assistant"
model: "default"             # or "default-vision", or an Ollama model
max_tool_turns: 8
tools: ["imap_read_emails", "imap_move_email"]
skills: ["mail_triage"]
preload_skills: false
---
You sort the user's mails into folders. …
```

Files live in `agents/`, directly or in sub-folders that keep together what belongs together
(`agents/invoices/invoice_reader.md`); the file name without `.md` is the agent's name,
wherever the file is (see [flows](flows.md#keeping-things-together-sub-folders)). The whole text below the frontmatter is the system prompt.
`vaf_default` is the fallback and cannot be deleted.

### Three default agents

A general agent costs context: every tool's description and every
skill's summary is in each call, before the first word of the question.
New projects get three, from small to large, so the choice is visible:

| Agent | Tools | Skills | Before the first question | For |
|---|---|---|---|---|
| `vaf_slim` | 8: web search, read a page, date, calculator, skills, session history, sub-agents | the delegation skills | ≈ 2k tokens | 8–16 GB of GPU memory; the fastest first answer |
| `vaf_default` | 28: also the knowledge base, memory, PDFs and tables (reading), places and routes, API requests, flows | weather and delegation skills | ≈ 6k tokens | the everyday choice |
| `vaf_max` | all | all | ≈ 11k tokens | 64 GB of (shared) memory and more |

**One context size for all agents:** every agent VAF ships has `num_ctx:
default`, which is `VAF_DEFAULT_CONTEXT` (32768), as `model: default` is
`VAF_DEFAULT_MODEL`. Ollama reloads a model whose `num_ctx` changes: with
different sizes, every hand-over between agents of the same model (Trico
to `email_manager` and back) cost a reload, seconds each way. On a small
GPU set `VAF_DEFAULT_CONTEXT=16384` for all of them (measured on the Ryzen
test machine, 2026-10-05: a sub-agent's *Load* went from seconds to 0.01 s).
A number in an agent file is still possible, for an agent that really
needs another size and whose reload you accept: `vaf_builder` and
`vaf_flow_writer` have 98304, because a changed flow plus its thinking
filled 32k (qwen3.8:27b: 18k in, 14k out, the flow file broke off) and a
draft with `think: medium` 64k (2026-12-11), and they run seldom and alone. To keep two sizes loaded
at once, make a second Ollama model for the large one (a Modelfile `FROM
gemma4:12b` with `PARAMETER num_ctx 65536`, `ollama create gemma4-64k -f
…`) and give that agent this model: Ollama loads both side by side (each
takes its own memory; `OLLAMA_MAX_LOADED_MODELS` limits how many).

**Which flows use it:** a chip in the inspector's header ("3 flows"; a
click lists them; an edit changes them too). Deleting a flow
offers to delete its tasks and agents no other flow uses; agents are not
ticked, as they also work in the chat and as sub-agents.

**The system prompt as sent:** The *System prompt* chip in the inspector's header builds the
system prompt the way a run builds it, from the file as it is in the
editor (saved or not), with no model call: *In the chat* or *As a task or
flow step*. Above the text, a box lists what VAF adds to the file and
why: the skill list (`skills:`), preloaded skill instructions
(`preload_skills: true`), the default prompt for a file without text, the
rule on outside content (a tool that reads outside content, or a task
run; see [tools](tools.md#outside-content-and-lasting-facts)). Below it,
the tools whose descriptions go along with every call. Nothing the model
reads before your question is missing from this view. To keep what a run
really sent, set `RECORD_SYSTEM_PROMPTS=true` in the project's `.env`
(see [flows](flows.md#the-run-record)).

**What an agent costs before the first question:** a chip in the
inspector's header ("≈ 1,288 tok · 4 %"); a click shows it in detail: system prompt, skills' summaries and tools'
descriptions, in tokens and as a share of `num_ctx`. While you edit, an
estimate from text length; *Measure* lets the agent's model count it
(three short calls with one output token; it loads the model): each chat
template renders tools its own way (for `vaf_default` with gemma4: 5,660
measured, 6,774 estimated). The tool picker shows each tool's estimate
(≈ tok). All of it is prefilled again in every new chat and fills the
context before any tool result: fewer tools, faster first answers. What
the turn adds (tool results, thinking) usually costs more: the telemetry
under an answer shows the whole. Its context bar is the fullest single
model call of the turn: every tool round is a new call that sends the
whole conversation again, so the prefill tokens under it count the same
prompt once per round (a question with three tool calls: four calls),
while the context holds it once.

What the smaller two lack, they hand to the specialized agents through
the `delegate_*` skills (mail, documents, images, knowledge base, long
histories), each of which runs in its own context. `vaf_slim` leaves
out `num_gpu: 99`: on a small GPU Ollama then puts what does not fit on
the CPU. `vaf bench --agent vaf_slim,vaf_default,vaf_max`
measures the three with your models ([measuring models](../reference/cli.md#measuring-models)).
Projects created before 2026-10-05 keep their `vaf_default` with every
tool (it is `vaf_max`); `vaf examples update` adds the two others
(and lists `vaf_default` as changed, kept), and set `num_ctx: default` in
your agents to spare the reloads.

### Tool rounds, and what the model is told

**Tool rounds (`max_tool_turns`, default 10):** how many times in one
answer the agent may call tools (one round can hold several calls). If
it still wants tools after the last round, the chat shows *Tool limit
reached* and the agent has to answer with what it has. `0` makes an
agent that only answers. A call repeated right after itself (same tool,
same arguments) is not run again; the agent is told to use the result it
already has, and after two such rounds it has to answer. Loops of small
models end this way instead of using up the whole budget.

**An answer Ollama stops:** Ollama reads a model's tool calls while it
writes them and stops the answer when it cannot: a tool the model
invented (`calculate` for `calculator`), arguments that are no JSON, a
model repeating itself until Ollama's limit ("token repeat limit
reached"). That answer is dropped (its text leaves the chat again), the
chat shows a notice, and the model is told what went wrong and answers
again; after two such answers in a row, or for any other error of
Ollama, the turn ends with the error. Before 2026-12-21 the first one
ended the turn, with every tool call made so far.

What the model is told in these cases, word for word (nothing else is
added to what it sees; the system prompt is the agent's):

- After the last round, before the answer without tools: *[SYSTEM
  ANNOUNCEMENT: No more tool calls are possible in this answer; the tool
  budget is used up. Do not plan or announce further tool calls. Answer the
  user's request now, using only the results above. If something is still
  missing, say what it is and that the user can ask again to continue.]*
- As the result of a repeated call: *Not run again: this is the same call
  of \<tool\> with the same arguments as just before; its result is
  above. Use it, change the arguments, or give your answer.*
- After an answer Ollama stopped, as a message: *[SYSTEM ANNOUNCEMENT:
  Your last answer could not be read and was dropped:* then one of *there
  is no tool '\<name\>'. Did you mean '\<tool\>'? Your tools: … Call one of
  them by its exact name, or answer.]*, *the arguments of your call of
  \<tool\> were no valid JSON (…). Write the call again: one JSON object,
  every key and every text in double quotes, e.g. {"headers":
  {"User-Agent": "Mozilla/5.0"}}.]* or *it repeated the same words until it
  was stopped. Answer again, shorter, without repeating yourself.]*
- For a task with a JSON answer after the tool loop: the request quoted in
  [tasks](tasks.md#walkthrough-the-tasks-view).

The announcements are not kept in the session history.

**Session history:** in the chat (and in flow steps with
`session_history`), the agent gets the last turns of the session, at least
`VAF_HISTORY_TURNS` (default 5), whole as long as they fill at most half of the
agent's `num_ctx` (`VAF_HISTORY_CONTEXT_SHARE`). Beyond that the tool
results of older turns become outlines, oldest turn first, never the
newest, so a spreadsheet read three turns ago does not fill the context
on every turn.

The history changes in steps, for Ollama's cache: Ollama reuses what it
read for the last call up to the first token that differs, so a history
that dropped its oldest turn on every prompt made it read everything
again each time (25,000 tokens of history: about 25 s with gemma4:26b,
70 s with inkling-2-mini, two minutes with qwen3.8:27b). The window's
start moves 5 turns at once (with the default: 5 turns sent, then 6, 7, 8,
9, then 5 again), and the turns it held at that step lose their skills and,
beyond a quarter of the context, their long results only then; between
the steps each prompt is the previous one plus the new turn. When even
that does not fit, every turn but the newest becomes an outline at once,
not one more each prompt; and when even that is too much, the newest
becomes an outline too and the oldest turns go, until the history fits.
The tool calls' arguments count as well, and long texts in them (the
`text` of `write_text_file`, the `new` of an edit) are left out of older
turns with the turn to read them in full: a file written three times is
otherwise all in the history (in one session 80,000 characters, about
23,000 tokens unseen by the budget, so every prompt after it overflowed).

When a model call runs into the end of its context (Ollama's
`done_reason: length`), the chat says so: "(No answer: the context was
full (num_ctx …)…)" instead of a blank answer, or a notice under an
answer that may be cut off. Whether it worked, the *Prefill* pace under an
answer shows (high with the cache).

A notice also says when far fewer tokens arrived than the model wrote
(Ollama's count, `eval_count`, against about four characters a token,
a digit one, as Qwen and Gemma split numbers into digits;
answers of 200 tokens or more): Ollama reads each answer with a parser of
the model's family, and qwen4's takes its `<tool_call>` token for the
start of a tool call even in a text about tool calls, holds everything
after it back and drops it without an error. The answer then ends in the
middle of a sentence; the log has a warning, the run record the notice.
Run it again, or use another model for it. Ollama's own settings matter too: see
[Ollama's settings](../reference/configuration.md#ollamas-settings-for-vaf).

An outline keeps a result's first line, its headings and
the first line of each list item (for JSON its keys and how many items),
and says how long the result was and that `session_history_read` shows it
all; for a tool that shows a current state (`list_flows`, `list_files`,
`get_flow_run` …) it adds "call it again for the current state". Listing
tools start with a head line (`Flows (14): answer_email, …`) that an
outline keeps. Skills loaded in older turns are always left out: the
agent loads the one it needs now. If the session is longer, the
agent is told so, and with the tools `session_history_search` and
`session_history_read` (in the default tools) it looks older turns up
itself: "what did we decide about the Miller offer?" works after 50 turns
as well. The telemetry under an answer says what of the history the model got:
"📜 Context: 5 earlier turns sent · 2 shortened to outlines · skills of 1
older turn left out · 12 older turn(s) not sent". Beside it,
**What the model got** opens the answer's last model call word for word:
the system prompt, the history as it was shortened, the tool results and
the prompt, with the options and the tools offered. It is in parts: the
system prompt, each earlier turn sent (by number, "whole" or "tool results
shortened to outlines"), and this answer (its prompt and its tool rounds),
so five turns sent are five parts; the turns before them are only in the
session history. VAF keeps it in
memory for the newest answers only, not stored: after a restart, or for a
run of `vaf` on the command line, the dialog says it is not kept.

**Thinking in the history:** `include_thinking_history` says whether the
thinking of earlier turns goes back to the model; within a turn the model
keeps it between its tool rounds anyway. `auto` (the default) decides by
the model's family as `ollama show` reports it: **left out for gemma4**
(its guidelines say so), **kept for every other model**. Kept, the history
is what the model saw during the turn, and Ollama reuses its cache across
turns (measured with qwen3.8:27b, 2026-10-05: the follow-up's first call
4 s instead of 27 s); the price is context, which fills faster (24k
instead of 18k after two weather questions). `true` or `false` in the
file decides for the agent whatever the model; most agents name
`model: default`, so leave it at `auto` unless the agent always runs one
model. The telemetry of each turn says what it came to ("thinking of
earlier turns: left out (auto: gemma4 family)"); without an answer from
Ollama the model's name stands in for the family. Measured for gemma4,
qwen3.8 and inkling-2-mini in the
[model benchmarks](../reference/model_benchmarks.md#thinking-of-earlier-turns-kept-or-left-out-2026-11-26). The history gives each turn
back as the model saw it (a round's tool calls in one message), so Ollama
can take it from its cache.

**Ollama options** (`options:` in the frontmatter) go to Ollama as they
are; VAF adds none. An option the file leaves out is Ollama's own default:
without `num_ctx` that is the server's context size (`OLLAMA_CONTEXT_LENGTH`,
often 4k), too small for an agent with tools. Every agent VAF ships, and
every new agent file, names its `num_ctx`; the telemetry says "Ollama's
default" when an agent sets none. (Until 2026-10-05 VAF added `num_ctx:
16384` and `num_thread: 1` unseen; agents of your own without `num_ctx`
now get Ollama's default: add `num_ctx: 16384` to keep what they had.)

What a model brings itself (`ollama show`, under *Parameters*: e.g.
`draft_num_predict 3` and `temperature 1` for gemma4) applies unless the
file names the option. The agents VAF ships leave `draft_num_predict` (how
many tokens a draft head guesses ahead) to the model: for `gemma4:12b`
its own 3 and the 4 VAF set until 2026-11-10 wrote equally fast, and
`nemotron-3.5-lightning` writes faster with its own 2. Set it in an agent
only for a model without a value of its own, or when you measured that
another one is faster (`vaf bench … --option draft_num_predict=N`):
`qwen4` writes 67 tokens a second with 2 against 53 with its own 4.

Options measured for particular models stand as comments in the agents
VAF ships (every agent of a new project, `vaf_flow_writer`,
`vaf_builder`, Trico): for gemma4, the default model, that it needs
nothing; for qwen4 `think: low` and `draft_num_predict: 2`, and where an
agent sets `think: false` Qwen's sampling without thinking
(`temperature 0.7`, `top_p 0.8`, `presence_penalty 1.5`; its model file
brings the one for thinking); for inkling-2-mini its level and
Unsloth's sampling; for flint-1.1 `think: false` (`vaf_default`,
`vaf_max`). **If you chose another model than gemma4** (qwen4
above all, which otherwise thinks at `high` in every agent without
`think`), uncomment those lines (in the inspector's file view; a
built-in agent then becomes a project copy, which keeps the comments).
Projects made before 2026-12-08 have the comments only in `vaf_default`
and `vaf_max`. So the comments are seen: `vaf setup` says after the model
choice whether the agents carry options for the chat model chosen, and
the agent view shows a note above the fields while the file has options
measured for the agent's model still commented out ("Options measured
for qwen4 stand as comments under options (think: low, …)"). Once a line
of that model's block is in use, the note is gone.

**Which model answered:** the telemetry under an answer names the model in
its header and lists the Ollama options the turn ran with (`num_ctx`,
`think`, …); the log's line *Job … started* names model and context size
too. An agent file changed later (another model for a test) does not
change what an older turn shows. Turns from before 2026-10-05 show the
model, not yet the options.

**Trico**, built into VAF (see below), is made for conversation. His
name says what he does: *tri*, three, brought together (*co*): the
model's judgment, the tools' work and your decision; like *tricot*, many
threads knitted into one piece. He gets to know you: asks for your name early and, over time, about your
work, interests and how you like answers, and keeps that in memory, one
fact per key (`family_son_bruno_age`), so he knows you in the next
conversation too (ask him what he knows about you,
or to forget something). His facts are his own unless they are about you
and any agent may use them (name, place, language); rules you give him
("answer briefly") are kept as `rule_…` and in front of him from the first
turn of every conversation. He has his own entry at the top of the sidebar: a
calm chat with only him (his file in the inspector beside it, where the
documents he shows open too), always in his session `trico`, one ongoing
conversation instead of a new one each time (picking him in the Workbench
opens the same session) (the short history and the session history tools
keep it light, however long it gets). Any agent can have that:
`session: <name>` in its file (typed into the text; the form has no field
for it). The
*Agents* view keeps its own test session per agent (`agent-trico`), and
every message there starts it afresh (history cleared, attached files
stay), so a test always starts from the same point; conversations over
several turns belong in the Workbench.

### The default agent's prompt

`vaf_default`'s and `vaf_max`'s prompt (2026-12-18) is a short order
rather than a list of musts: general questions from what the model knows,
a skill when the question is its subject, tools for what it cannot know
(today's data, the project's files, arithmetic), flows for recurring jobs;
when a tool fails, one more try only if changed arguments could help;
never a made-up result. `vaf bench` with gemma4:12b, gemma4:26b and qwen4
found every city and the warmest as before, and chats with gemma4:12b
followed the order (no tool for a general question, the calculator for
arithmetic, the weather skill, no second try for a domain that cannot
exist): [model benchmarks](../reference/model_benchmarks.md).

### Built-in agents

`trico`, `vaf_builder` (the assistant that writes agents, tasks,
skills and flows in the Workbench), `vaf_flow_writer` (writes and corrects
the drafts of *Build a flow*: `vaf_builder` without the check and the
building blocks as tools, since the flow does both around it) and
`vaf_flow_reviewer` (answers the design checklist of
*Build a flow* when you ask for a design review) ship with VAF, like the built-in skills: every project has them,
and they improve with every update. `vaf_builder` and `vaf_flow_writer` run on `model: default-builder`, the
app setting `VAF_BUILDER_MODEL` (unset: the default model): writing flows asks more of a
model than running them. The inspector marks them *built-in*.
Saving one there (e.g. with another model) writes a **project copy**
(`agents/trico.md`) that replaces the built-in agent in this project; the
inspector marks it *project copy*, and ↺ *Reset to built-in* deletes the
copy. Projects from before this had their own `agents/trico.md` and
`agents/vaf_builder.md`: those count as project copies; reset them to get
the current versions. The flow *Build a flow* and its tasks are built in
the same way (see [Flows](flows.md)).

Trico can also start the project's flows for you (after your approval)
and hears back when they stop; see [flows from the chat](tools.md#flows-from-the-chat). Before a job of several steps (several pages to search
and read, several files, adding to the knowledge base, something to send
or file) his prompt has him look at the project's flows first
(`list_flows`): asked to collect sources "for my knowledge base",
mistral-5-nano did the searching, reading and adding by hand in six
tool rounds, without the review and the rating of *Collect sources*
(2026-12-20).

### Delegation: no sub-agent without a skill

An agent hands work to another one with `run_sub_agent`, but only to agents
one of its skills names (`agents: [email_manager]` in the skill's
frontmatter). The skill says when to delegate, what to put into the task
and what comes back; the system prompt stays short (only the skill's name
and description are in it until it is loaded). The sub-agent works in a sub-session of
the caller's (`<session>/sub_…`): in the dashboard's *Sessions* it is
listed under its session with the agent and the task it got, and opens in
the Workbench, so what it did (its tool calls, its answer, its telemetry)
can be checked later. Searching there for an agent's name
(`email_manager`) finds the sessions that delegated to it. Asked for another agent,
`run_sub_agent` refuses and names the agents the caller's skills cover, so
invented agent names go nowhere.

A sub-agent does not remember earlier requests: each `run_sub_agent` call
starts afresh. What a next step needs must come back in the result and go
into the next task. `delegate_email` shows it: `email_manager` returns each
mail with its ID and folder, and a next step ("delete these") names the
mails by ID and folder, not by subject; `email_manager` then acts on those
IDs without searching again.

The template brings one delegation skill per agent worth handing work to:
`delegate_email` (email_manager), `delegate_documents` (document_designer),
`delegate_images` (vaf_image_analyzer), `delegate_history` (vaf_session_summarizer),
`delegate_knowledge` (vaf_knowledge_analyzer; for a whole book or folder
the flows that read every part, `summarize_document` and
`synthesize_documents`, when the project has them) and `delegate_general`
(vaf_default, for one part of a bigger job). Trico lists them all; those
a project lacks are left out. For your own agent: write a skill like these
and add it to the delegating agent's skills.

Trico is livelier on `gemma4:26b`: `ollama pull gemma4:26b`, then set
`model: gemma4:26b` in his file (or pick it in the inspector). He starts on
the default model (gemma4:12b), which every project has; there he is a bit
drier. His prompt gives him a personality: warm, curious, a light touch of
humour, his own view.

**Thinking:** `think` under `options` sets how much a thinking model
reasons before answering: `false` (off) or `true` (Trico), or a level
for models that have them. Which ones a model knows, `ollama show <model>`
lists under *Capabilities › thinking › levels* (qwen3.8:27b: `false`,
`low`, `medium`, `xhigh`, default `medium`); `false, true` there means
on/off only, and a level then means *on* (qwen3.6:35b). gpt-oss (`low`, `medium`, `high`, default `medium`, no `false`) cannot switch thinking off:
`false` changes nothing there (measured: 9 minutes for *Synthesize
documents* with `false`, 3:43 with `"low"`). qwen3.6:35b (`false, true`)
with `"low"` thought at full length: *Synthesize documents* was stopped after 17
minutes (4:01 with `false`). His system prompt also tells him when to search
the session history and when to read a turn in full. For "summarize our
conversation" he calls the sub-agent `vaf_session_summarizer`, which reads
the turns in its own context (a sub-agent reads its caller's session
history) and returns only the summary. Copy both files into an existing
project's `agents/` to use them there.

## When to use it

- A job with its own tools and rules: a mail assistant that may move but
  not send, a researcher that may search the web and the knowledge base.
- Fewer tools and a focused prompt make small local models more reliable
  and limit what a prompt injection could do.

## Walkthrough: the Agents view

1. Open **Agents** in the sidebar. *Agent* chooses the agent you edit; its
   file opens in the agent inspector on the right (model, tools with the
   🛠 picker, skills with the 🧩 picker, *Preload skills*, the prompt).
   ⊕ creates a new agent.
2. **Run / Edit** on the left (like in Flows) decides who answers in the
   chat. **Run**: the agent itself, to **try it**. **Edit**: a *Builder*,
   `vaf_builder` unless you choose another one (created in the project on
   first use; it knows `agent_authoring` and answers with a complete agent
   file). The *Builder* selector can hold any agent, e.g. a builder of your
   own with another model; mode and builder are remembered. An agent with
   tools that it writes says what to do when a tool fails (try once more
   with changed arguments, then say what failed), so the agent neither
   repeats the same call nor makes up a result.
3. **→ Agent inspector** under such an answer takes the file into the
   inspector; it replaces the content there, nothing is saved yet. *Save*
   writes `agents/<name>.md`; a new agent becomes the chosen one, so you
   can try it right away. For a review or the next round, tick **Include
   agent file** in the input bar (Edit only): the message carries the file
   as it is in the inspector, unsaved edits included, and the box unticks
   itself after sending. In Run the box is hidden: the agent under test
   does not get its own file.
4. Each agent has its own chat session (`agent-<name>`).

The same button appears under answers with an agent file in every chat;
the Workbench keeps its own agent selector with 👁 and ⊕.

Approvals, tool rules and `auto_approve`: see [tools](tools.md); skills and
preloading: see [skills](skills.md).

## Under the hood

- Loading: `backend/core/agent_loader.py` (project file first, then
  `builtin_agents/`), `backend/schemas/agent_files.py` (`AgentConfig`; the
  API answers with `AgentInfo` and `AgentFile` from `schemas/agents.py`,
  `GET /api/v1/agents/{id}/file` for the inspector); building the system
  prompt with the skill list, the preloaded skills and the agents to
  delegate to: `backend/forge/ollama_agent/agent_factory.py`,
  `system_prompt_builder.py`.
- UI: `frontend/components/agents_ui.py` (the view: the Workbench chat with
  `fixed=True`), `agent_inspector.py`; finding agent, task and skill files
  in answers: `definition_text.py` (an agent names a `model`).
- Tests: `tests/test_agent_skills_prompt.py`, `tests/test_skill_inspector.py`.
