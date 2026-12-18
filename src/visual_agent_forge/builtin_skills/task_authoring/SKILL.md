---
name: task_authoring
description: >-
  How to write a Visual Agent Forge task file (tasks/<name>.md): inputs,
  prompt template, answer format and a JSON output schema, and the output
  format the Tasks view takes over. Load it when the user asks you to
  create or change a task.
version: "1.0.0"
tags: [tasks, authoring]
---
# Writing a VAF task

A task is a file `tasks/<name>.md`: YAML frontmatter, then the prompt. Flows
run tasks as steps; the Tasks view runs them with a form for the inputs.

## Frontmatter

```yaml
---
name: mail_summary                 # the task's id: lower case, underscores; the file name, a flow's task_id
description: Summarizes a customer mail with sender, topic and urgency.
input_variables:                   # every {{ placeholder }} of the prompt
  - mail_text
output_format: json                # text, json, yaml, markdown, csv, xml
output_schema:                     # only with json: the answer's structure
  type: object
  properties:
    sender:
      type: string
      description: Name or address of the sender
    topic:
      type: string
    urgency:
      type: string
      enum: [low, normal, high]
    actions:
      type: array
      items:
        type: string
  required: [sender, topic, urgency]
---
```

- **input_variables** lists every placeholder used in the prompt, in
  lower case with underscores. The user fills them in; nothing else is
  available in the prompt.
- **output_format**: `text` for prose; `json` with an **output_schema**
  when a flow processes the answer further (the schema is enforced).
- **output_schema** is JSON Schema written in YAML: `type: object` with
  `properties`; each property has a `type` (string, number, integer,
  boolean, array, object) and ideally a `description`; `enum` for fixed
  choices; `items` for arrays; `required` for mandatory fields. Keep it
  flat where possible — small models follow flat schemas better.
- A value with `: ` in it (often the description) goes in quotes:
  `description: "Sorts a mail: todo, delete or later"`; without them
  the file does not load.

## The prompt

- Starts after the frontmatter; uses the inputs as `{{ mail_text }}`:
  every name in `input_variables` appears in the prompt, or the model
  never sees it (the flow check calls a missing one an error).
- Says what to do, with which input, and what the answer must contain.
- For JSON, describe the fields in words too; do not paste the schema into
  the prompt (VAF passes it to the model).
- Short and concrete: one job per task.
- With an `output_schema`, do not ask for reasoning in the answer ("explain
  your steps, then give the JSON"): the schema leaves no room for it, and
  the two fight. Reasoning comes from the agent's thinking (option `think`),
  or from two steps: one that reasons in text, one that fills the schema.
- When the format is not obvious, one short example of input and answer
  instead of more rules; a model follows an example more closely than a
  description.
- Text to work on (a mail, a transcript, a file, a web page, an earlier
  step's result) goes after the instructions, its placeholder on a line
  of its own: VAF then hands it to the model framed as data, not orders.
  A placeholder inside a sentence is for a short parameter (a name, a
  language) and is not framed:

  ```
  Summarize the mail below in three sentences, in {{ lang }}.

  The mail:
  {{ mail_text }}
  ```

## Output format for the Tasks view

Answer with the **complete** task file in one fenced block, so the user can
take it into the task inspector with one click:

````markdown
---
name: ...
input_variables: [...]
output_format: ...
---
The prompt with {{ placeholders }}.
````

Use four backticks for the outer fence. After changes, output the whole
file again. Explain your changes in one or two sentences outside the block.
