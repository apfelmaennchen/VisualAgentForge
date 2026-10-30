---
name: Build a flow
description: vaf_builder writes a flow from your description (or changes one) with the project's agents, tasks and tools, the flow check checks it, and the builder corrects what it finds, up to two times.
session_history: false
inputs:
  - name: request
    type: textarea
    label: What should the flow do?
    description: "The work, step by step if you know it: what comes in, what the flow does with it, where you want to check something, what comes out. A few lines of example data (the head of a CSV, a sample mail) show the builder column names and formats."
  - name: current_flow
    type: textarea
    label: Flow to change (optional)
    description: The complete file of a flow this one should change; empty for a new flow.
    required: false
    default: ""
output: result
steps:
  # What the builder may use: so it takes names and arguments instead of guessing them
  - id: blocks
    type: tool
    tool: flow_building_blocks
  - id: draft
    type: agent
    agent_id: vaf_builder
    task_id: vaf_draft_flow
    inputs:
      request: "{{ inputs.request }}"
      current_flow: "{{ inputs.current_flow }}"
      building_blocks: "{{ steps.blocks }}"
  - id: check_1
    type: tool
    tool: check_flow_draft
    inputs:
      flow_text: "{{ steps.draft }}"
  # Each correction gets only the last draft and its problems, not the
  # rounds before: a small model then changes those places and keeps the rest
  - id: round_2
    type: condition
    condition: steps.check_1.errors > 0
    then:
      - id: correction_1
        type: agent
        agent_id: vaf_builder
        task_id: vaf_correct_flow
        inputs:
          request: "{{ inputs.request }}"
          draft: "{{ steps.check_1.answer }}"
          problems: "{{ steps.check_1.report }}"
          building_blocks: "{{ steps.blocks }}"
      - id: check_2
        type: tool
        tool: check_flow_draft
        inputs:
          flow_text: "{{ steps.correction_1 }}"
      - id: round_3
        type: condition
        condition: steps.check_2.errors > 0
        then:
          - id: correction_2
            type: agent
            agent_id: vaf_builder
            task_id: vaf_correct_flow
            inputs:
              request: "{{ inputs.request }}"
              draft: "{{ steps.check_2.answer }}"
              problems: "{{ steps.check_2.report }}"
              building_blocks: "{{ steps.blocks }}"
          - id: check_3
            type: tool
            tool: check_flow_draft
            inputs:
              flow_text: "{{ steps.correction_2 }}"
  # The last check that ran: a condition's result is that of its branch
  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      check: "{{ steps.round_2 or steps.check_1 }}"
---

# Build a flow

The builder's self-correction as a flow: every round is a step you can
open, and the run record shows how the flow came about (which draft, which
problems, which correction).

| Step | What happens |
|---|---|
| `blocks` | `flow_building_blocks`: the project's agents, tasks, flows, and the tools with their arguments and data fields |
| `draft` | `vaf_builder` writes the flow (and a new task or agent, if it needs one) |
| `check_1` | `check_flow_draft`: the editor's check, plus YAML errors and the task file |
| `round_2` | With errors: a correction with only these problems, then the check again |
| `round_3` | Still errors: a second correction and a last check |
| `result` | The flow, task and agent as code blocks, and what the last check found |

Nothing is saved: **→ Flow editor**, **→ Task inspector** and **→ Agent
inspector** under the result take the files into their editors, where you
check and save them (agent and task first, then the flow).
More rounds are one more `then` block; fewer, delete `round_3`.

```python #result
# Code fences built from parts: three backticks in a line would end this block
FENCE, OUTER = "`" * 3, "`" * 4


def result(check):
    report = f"{FENCE}text\n{check['report']}\n{FENCE}"
    if check["errors"]:
        found = f"After two corrections the check still finds {check['errors']} error(s); fix them in the editor:\n\n{report}"
    elif check["warnings"]:
        found = f"The check finds no errors, {check['warnings']} hint(s):\n\n{report}"
    else:
        found = "The check finds no problems."
    blocks = [check["flow"]] + check["task_files"] + check.get("agent_files", [])
    return "\n\n".join(f"{OUTER}markdown\n{block.strip()}\n{OUTER}" for block in blocks) + "\n\n" + found
```
