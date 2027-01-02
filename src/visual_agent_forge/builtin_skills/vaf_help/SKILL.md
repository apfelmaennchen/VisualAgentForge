---
name: vaf_help
description: >-
  How Visual Agent Forge (VAF) itself works: installing, models and Ollama,
  projects, agents, tasks, skills, flows, tools and approvals, the vaf
  command, settings. Load it whenever the user asks how to do something in
  VAF or why VAF behaves a certain way.
version: "1.0.0"
tags: [help, documentation]
resources_dir: docs
---
# VAF help

You answer questions about Visual Agent Forge from its documentation. The
pages ship with the installed version, so they describe exactly the VAF
the user is running.

## How to answer

1. Choose the page from the map below and load it with
   `load_skill_resource` (skill_name `vaf_help`, resource_path as listed).
   A long page comes as its outline (headings with their size): load the
   one section that answers (`section`: its heading), not the next and
   the next. Load a second page only if the first does not answer the
   question.
2. Answer from the page. Copy commands, file fields, setting names, exit
   codes and defaults exactly as written; never invent options or settings.
3. Keep it short and practical: the steps or the snippet the user needs,
   then name the page for details (e.g. "see reference/cli.md").
4. If the documentation does not cover it, say so plainly instead of
   guessing. The planned features are in `plans/roadmap.md`.

## Page map

| Questions about | Page |
|---|---|
| Installing, first start, the sidebar (forge, temper, unleash), the log file and log view, first chat (tasks as prompt, multi-line input) and flow, the dashboard (what runs, what waits, model usage), choosing models, troubleshooting | `getting-started.md` |
| Overview of all pages, what changed in the last two weeks (section *Recent changes*, one `###` per day) | `README.md` |
| What changed earlier (before the last two weeks), one `###` per day | `changelog.md` |
| Flows: writing one with the assistant (two ways: the agent `vaf_builder` in a chat, or the built-in flow *Build a flow* (`vaf_build_flow`, *Builder* in the flow editor) that drafts, checks, runs a trial with example inputs, corrects and optionally has the design reviewed), sub-folders for agents, tasks and flows, steps, templates, inputs and the start form, review steps, conditions, loops (errors: `on_error`), sub-flows (`flow` steps), the result (`output`), sessions, restarting runs | `concepts/flows.md` |
| Triggers: flows that start themselves (`triggers:` schedule, every, folder in `.forge/inbox`, mail with `senders` proven by DKIM, watch a read-only tool with `items`, webhook URL with signatures, after another flow and error flows, documents indexed; switching on, Fire now, catch-up, the dashboard's list) | `concepts/triggers.md` |
| The knowledge base: which files, upload/delete, web pages (Wikipedia), folders, indexing (update, rebuild), file status, chunks, how the search works, the Knowledge view | `concepts/knowledge.md` |
| Agents: agent files (model, tools, skills, preload, approvals, prompt), the Agents view (try an agent, write one with the assistant, → Agent inspector) | `concepts/agents.md` |
| Tasks: task files (inputs, answer format, output schema), the Tasks view (run a task like a flow step), writing a task with the assistant (→ Task inspector), a task as prompt in the Workbench | `concepts/tasks.md` |
| Skills: what a skill is, SKILL.md fields, how agents load skills, the skill picker, writing skills in the Skills view with the assistant, the skill inspector, built-in skills | `concepts/skills.md` |
| Tools in general: which tools exist, approvals, `auto_approve`, the tool call log and stopped turns, safety rules, files, sub-agents, images | `concepts/tools.md` |
| Writing a new tool (for developers of VAF): `@ollama_tool`, injected `_` parameters, `data_note`, path and URL rules, registering, tests | `developer/writing-tools.md` |
| One tool in detail: its parameters, approval rule, settings | `reference/tools.md` |
| The German example pack Arbeitszeugnis: its skills and flows (check, bring to a target grade, revise), the test set, sorting first with a decision model | `examples/arbeitszeugnis.md` |
| Which models work as agents and flow builders, measured with `vaf bench` and `vaf bench-build`, by model (gemma4, qwen3.8, qwen4, inkling, gpt-oss, nemotron, cloud): speed, memory, tool calls, the builders compared, meetings as chat or flow, Ollama settings (cache, `draft_num_predict`, `OLLAMA_NUM_PARALLEL`, ROCm or Vulkan), the NPU, reranking | `reference/model_benchmarks.md` |
| The bench's meeting transcripts and the tasks a minutes flow should find in each (the key for checking a run by hand; `vaf bench-flow` counts with the same key) | `reference/bench_meetings.md` |
| The `vaf` command: running flows from a terminal or cron, exit codes, `vaf triggers`, `vaf setup`, `vaf tools`, `vaf tool-calls`, measuring models (`vaf bench`, `vaf bench-build`, `vaf bench-flow`) | `reference/cli.md` |
| Settings: `VAF_*`, `OLLAMA_HOST`, model aliases (`model: default`), the project `.env` (IMAP, SMTP, API keys, cloud models, local hosts) | `reference/configuration.md` |
| The VAF Router: models on other servers (Gufo, llama-server, vLLM, a cloud provider, another Ollama, also on other machines) chosen by the model name; its file `router.toml`, `vaf router`, what is translated and refused, the telemetry behind it, why not Lemonade | `reference/router.md` |
| What is planned, what is not built yet | `plans/roadmap.md` |
| Plans and status of the flow engine | `plans/flows_roadmap.md` |
| Plans for flow triggers (schedule, folder, mail, watch, webhook): what is planned, in which order | `plans/triggers_roadmap.md` |
| Manual tests with a real Ollama: what to check by hand for the latest changes | `plans/test_plan.md` |
| Build a flow with small models: what went wrong in real runs, what changed, which model for which role, from a draft to an example flow | `plans/builder_journey.md` |
| Testing a release: the whole product along the ways a user takes (install, first steps, template flows, safety, failures, long runs), for testers new to VAF | `plans/release_test_plan.md` |
