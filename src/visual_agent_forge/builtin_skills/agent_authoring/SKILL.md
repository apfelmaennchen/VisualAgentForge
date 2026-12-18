---
name: agent_authoring
description: >-
  How to write a Visual Agent Forge agent file (agents/<name>.md): model,
  tools, skills, approvals and a focused system prompt, and the output
  format the Agents view takes over. Load it when the user asks you to
  create or change an agent.
version: "1.0.0"
tags: [agents, authoring]
---
# Writing a VAF agent

An agent is a file `agents/<name>.md`: YAML frontmatter, then its system
prompt. Chats, tasks and flow steps run on an agent.

## Frontmatter

```yaml
---
name: "mail_assistant"             # lower case, underscores; the file name
model: "default"                   # "default", "default-vision" or an Ollama model
max_tool_turns: 8                  # rounds of tool calls per answer (default 10); 0 = no tools
tools:                             # only what the job needs
  - "imap_read_emails"
  - "imap_move_email"
  - "smtp_send_email"
skills:                            # skills it may load; a list, not "*", if possible
  - "mail_triage"
preload_skills: false              # true: skills' instructions in the prompt (a few skills only)
approval_required: []              # also ask before these tools ("*": before every tool)
auto_approve: []                   # run these without asking (unattended flows only)
include_thinking_history: auto     # earlier turns' thinking: by the model (left out for gemma4); leave it at auto
options:
  num_ctx: default                 # VAF_DEFAULT_CONTEXT; a number only if the agent really needs another size (Ollama then reloads the model)
  think: false                     # for an agent that answers one short judgement or summary (a flow step per item); leave it out where reasoning helps
---
```

- **tools**: few and fitting. Fewer tools make small models choose better
  and limit what a prompt injection could do. Use only tool names that
  exist in VAF (the tool reference lists them); `["*"]` only for a
  general assistant.
- **skills**: procedures the agent loads when a task needs them.
  `preload_skills: true` for special agents with one or two skills.
- **model**: `default` unless the job needs something else (images:
  `default-vision`).
- Sending mails, deleting and non-GET API calls ask for approval by
  default; do not put them into `auto_approve` unless the user wants an
  unattended agent. `memory_store_fact` asks once outside content (a
  file, page, mail, search hit) is in the conversation: a planted
  instruction must not become a lasting fact unseen. Leave it out of
  `auto_approve` for agents that read the web or mail.

## System prompt

- Who the agent is and what its job is, in one or two sentences.
- How it works: the steps, which tool for what, what it must never do.
- With tools: what to do when a tool fails (try once more with changed
  arguments, then say what failed), so the agent neither repeats the same
  call nor makes up the result.
- How it answers: language, length, format.
- Short and concrete: small local models follow 15 clear lines better
  than 100.

## Output format for the Agents view

Answer with the **complete** agent file in one fenced block, so the user
can take it into the agent inspector with one click:

````markdown
---
name: "..."
model: "default"
tools: [...]
---
The system prompt.
````

Use four backticks for the outer fence. After changes, output the whole
file again. Explain your changes in one or two sentences outside the block.
