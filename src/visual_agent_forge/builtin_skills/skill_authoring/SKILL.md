---
name: skill_authoring
description: >-
  How to write a good Visual Agent Forge skill (SKILL.md): frontmatter
  fields, a description that tells agents when to load it, short step-by-step
  instructions, and the output format the Skills view takes over. Load it
  before writing or improving a skill.
version: "1.0.0"
tags: [skills, authoring]
---
# Writing a VAF skill

A skill is a folder `skills/<name>/` with a `SKILL.md`: YAML frontmatter,
then Markdown instructions. Agents that list the skill see only its name and
description; they load the instructions (with `load_skill_profile`) when a
task needs them. Files next to `SKILL.md` (templates, examples, reference
data) are read with `load_skill_resource`.

## Frontmatter

```yaml
---
name: weekly_client_report        # lower case, underscores; the folder name
description: >-
  Writes the weekly client report from the time sheet (XLSX) and the
  notes in knowledge/clients/. Load it when the user asks for a weekly
  report or a client status summary.
version: "1.0.0"
tags: [reporting, clients]
tools: [analyze_tabular_file, knowledge_search]   # tools the steps use
---
```

- **description** decides whether an agent loads the skill: say what it
  does *and when to load it*, with the words a user would use. Two or three
  sentences.
- **tools**: only tools that exist in VAF (the tool reference lists them);
  the agent that uses the skill must have them too.
- **tags**: a few words for finding the skill.
- **agents** (only for delegation): the agents the skill hands work to with
  `run_sub_agent`, e.g. `agents: [email_manager]`. An agent can run a
  sub-agent only if one of its skills names it; the skill then says when to
  delegate, what to put into the task, and what comes back.

## Instructions

- Numbered steps the agent follows, in order; each step names the tool and
  the arguments that matter.
- Concrete rules instead of general advice ("dates as YYYY-MM-DD", "at most
  10 rows per table").
- What to do when something fails or is missing (ask the user, skip, stop).
- The expected output: format, sections, file name.
- Short: small local models follow 20 clear lines better than 200.
- No secrets (passwords, API keys); they belong into the project's `.env`.

## Output format for the Skills view

Answer with the **complete** SKILL.md in one fenced block, so the user can
take it into the skill inspector with one click:

````markdown
---
name: ...
description: ...
---
# ...
````

Use four backticks for the outer fence when the skill itself contains code
blocks. After changes, output the whole file again, not only the changed
part. Explain your changes in one or two sentences outside the block.
