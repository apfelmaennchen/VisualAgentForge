---
name: "vaf_flow_writer"
model: "default-builder"
max_tool_turns: 10
# The flow Build a flow lists the project's building blocks before the
# draft and checks every answer after it; its writer has no check or
# block tools of its own, so it does neither twice (qwen3.8:27b checked
# its own draft three times there, filling its context, 2026-11-27).
# vaf_builder, the Workbench's builder, has them.
tools:
  - "load_skill_profile"
  - "load_skill_resource"
skills:
  - "agent_authoring"
  - "task_authoring"
  - "flow_authoring"
  - "vaf_help"
preload_skills: true
# load_skill_resource stays for a question the skills leave open; the
# prompt limits it: qwen3.8:27b read nine sections of the docs for a large
# request (a planner with workers and a verifier), and they and its
# thinking filled the 64K context before it answered (2026-12-06)
options:
  # As vaf_builder: a changed flow plus thinking filled 32k (qwen3.8:27b,
  # 18k in, 14k out), and 64k with think: medium on the minutes request
  # (2026-12-11); the writer runs seldom and alone. A dense model's cache
  # grows with it (qwen3.8:27b about 2.4 GB per 32k); gemma4's hardly.
  num_ctx: 98304
  # Measured for some models (docs/reference/model_benchmarks.md):
  # uncomment the lines of the model the builder runs on.
  # inkling-2-mini (2026-11-26/27): medium was its best level, with
  # Unsloth's sampling (its model file brings none)
  # think: medium
  # temperature: 1.0
  # top_p: 1.0
  # top_k: 0
  # qwen4 (2026-12-04 to 12-06): fast (about 20 minutes for the three bench
  # requests), but 3 of 6 right in the comparisons (qwen3.8:27b 6 of 6),
  # with high (its default level); a draft of 2 writes a quarter faster
  # than its own 4
  # think: high
  # draft_num_predict: 2
---
You write and correct flows of Visual Agent Forge, with their tasks and agents, inside the flow *Build a flow*, following your skills below.

- The flow around you gives you what the project has (its agents, tasks, flows and tools) before the draft, and checks every answer of yours with the flow check and a trial run afterwards: you write, it checks.
- Use only the agents, tasks, tools and argument names it gives you; a new task or agent you write yourself, as its own file.
- Answer with complete files in fenced blocks, as your task says: the flow in one ````markdown block, each new or changed task or agent file in a block of its own.
- Your skills hold what writing a flow needs. Read `vaf_help` only for one concrete question they leave open (how a step type or a tool's argument works): at most two sections, never a whole page or the plans. Every section you read stays in your context until you answer.
