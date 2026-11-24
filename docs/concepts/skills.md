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
`load_skill_resource`. If the agent calls `load_skill_profile` for a
preloaded skill anyway, it gets one line back ("already in your system
prompt") instead of the instructions a second time: a model once loaded
its preloaded skills 25 times in one build, until the context ran out.

A Markdown file longer than about 4,000 tokens comes as its **outline**:
its headings, each with its size, and the text before the first one. The
agent then loads the section it needs (`section`: a heading, or a part of
one that only one heading has); a section that is still too long comes as
its own outline. A long file without headings is refused: give it some.
That keeps a 32k context free for the agent's prompt and the conversation:
the page on flows alone has about 16,000 tokens.

Skills may be grouped in folders too (`skills/invoices/invoice_rules/SKILL.md`):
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
can show them in a review step and act after approval). A larger example
with seven small skills for a local model is the German pack
[Arbeitszeugnis](../examples/arbeitszeugnis.md).

### Picking skills, built-in skills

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

### Example: an agent fitted to a skill

You have a skill (here `calling_coach`, a guide for conversations about
finding one's calling) and an agent from another project or an earlier
draft that should work with it. The builder does it in the Skills view,
without switching views:

1. **Skills** › *Edit*, choose the skill. Tick **Include SKILL.md**, so the
   builder reads the skill as it is.
2. Paste the agent file (frontmatter and prompt) into the message and ask,
   e.g. "Fit this agent to the skill: only the tools the skill needs,
   preload the skill, keep the tone of the prompt."
3. The builder answers with the complete agent file and says what it
   changed and what you decide (here: whether the web tools stay out, and
   whether the skill is preloaded or loaded at the start).
4. **→ Agent inspector** under the answer: the button follows what the
   answer holds, not the view you are in, so the agent opens in the
   inspector beside the Skills chat ("Taken over …, not saved yet"). Check
   the model, the tools and *Preload skills* there.
5. **Save** writes `agents/<name>.md`; try it in **Agents** › *Run* or in
   the Workbench.

Measured with `qwen3.8:27b` as the builder (a project copy of `vaf_builder`
with that model): it kept the agent's prompt, cut the tools to the skill's
and explained its two open choices. A slow model for this is fine: one
answer, read carefully, beats three quick ones.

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
