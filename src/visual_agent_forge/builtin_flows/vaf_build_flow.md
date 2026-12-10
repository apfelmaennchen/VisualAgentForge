---
name: Build a flow
description: vaf_flow_writer writes a flow from your description (or changes one) with the project's agents, tasks and tools, the flow check checks it, and the builder corrects what it finds, up to two times.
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
  - name: flow_name
    type: text
    label: Name of the new flow (optional)
    description: "The name the flow gets (its file is named after it); empty: the builder names it. The builder panel of a new, empty flow fills it in."
    required: false
    default: ""
  - name: example_inputs
    type: textarea
    label: Example inputs for a trial run (optional)
    description: "Values to try the flow on, as 'name: value' lines (file: rechnungen.csv), or just the value for its first input (the file). The builder names the flow's inputs after them, and a draft without errors runs on them: reading tools and its Python scripts for real (loops on their first two items), agents, sending and reviews as samples. What fails there goes into the next correction."
    required: false
    default: ""
  - name: design_review
    type: bool
    label: Design review by a model (experimental)
    description: "After the check, the agent vaf_flow_reviewer answers the design checklist (ok, concern, unsure, with why); its answers stand beside the questions in the result. Slower, and a second opinion, not a verdict: give vaf_flow_reviewer another model than vaf_flow_writer's."
    required: false
    default: false
output: result
steps:
  # What the builder may use: so it takes names and arguments instead of guessing them
  - id: blocks
    type: tool
    tool: flow_building_blocks
    inputs:
      current_flow: "{{ inputs.current_flow }}"
  - id: draft
    type: agent
    agent_id: vaf_flow_writer
    task_id: vaf_draft_flow
    inputs:
      request: "{{ inputs.request }}"
      current_flow: "{{ inputs.current_flow }}"
      flow_name: "{{ inputs.flow_name }}"
      building_blocks: "{{ steps.blocks }}"
      example_inputs: "{{ inputs.example_inputs }}"
  - id: check_1
    type: tool
    tool: check_flow_draft
    inputs:
      flow_text: "{{ steps.draft }}"
      example_inputs: "{{ inputs.example_inputs }}"
      current_flow: "{{ inputs.current_flow }}"
  # Each correction gets only the last draft and its problems, not the
  # rounds before: a small model then changes those places and keeps the rest
  - id: round_2
    type: condition
    condition: steps.check_1.errors > 0
    then:
      - id: correction_1
        type: agent
        agent_id: vaf_flow_writer
        task_id: vaf_correct_flow
        inputs:
          request: "{{ inputs.request }}"
          current_flow: "{{ inputs.current_flow }}"
          flow_name: "{{ inputs.flow_name }}"
          draft: "{{ steps.check_1.answer }}"
          problems: "{{ steps.check_1.report }}"
          building_blocks: "{{ steps.blocks }}"
          example_inputs: "{{ inputs.example_inputs }}"
      - id: check_2
        type: tool
        tool: check_flow_draft
        inputs:
          flow_text: "{{ steps.correction_1 }}"
          example_inputs: "{{ inputs.example_inputs }}"
          current_flow: "{{ inputs.current_flow }}"
          # A correction with only the changed task keeps this round's flow
          previous_answer: "{{ steps.check_1.answer }}"
      - id: round_3
        type: condition
        condition: steps.check_2.errors > 0
        then:
          - id: correction_2
            type: agent
            agent_id: vaf_flow_writer
            task_id: vaf_correct_flow
            inputs:
              request: "{{ inputs.request }}"
              current_flow: "{{ inputs.current_flow }}"
              flow_name: "{{ inputs.flow_name }}"
              draft: "{{ steps.check_2.answer }}"
              problems: "{{ steps.check_2.report }}"
              building_blocks: "{{ steps.blocks }}"
              example_inputs: "{{ inputs.example_inputs }}"
          - id: check_3
            type: tool
            tool: check_flow_draft
            inputs:
              flow_text: "{{ steps.correction_2 }}"
              example_inputs: "{{ inputs.example_inputs }}"
              current_flow: "{{ inputs.current_flow }}"
              previous_answer: "{{ steps.check_2.answer }}"
  # Optional: a second model answers the design checklist; the facts it
  # judges (outline, files) come from the last check that ran
  - id: review
    type: condition
    condition: inputs.design_review
    then:
      - id: review_input
        type: script
        script: review_input
        execution_mode: python
        inputs:
          check: "{{ steps.round_2 or steps.check_1 }}"
      - id: design_review
        type: agent
        agent_id: vaf_flow_reviewer
        task_id: vaf_review_flow
        inputs:
          request: "{{ inputs.request }}"
          outline: "{{ steps.review_input.outline }}"
          files: "{{ steps.review_input.files }}"
          tools: "{{ steps.review_input.tools }}"
          questions: "{{ steps.review_input.questions }}"
  # The last check that ran: a condition's result is that of its branch
  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      check: "{{ steps.round_2 or steps.check_1 }}"
      review: "{{ steps.review }}"
---

# Build a flow

The builder's self-correction as a flow: every round is a step you can
open, and the run record shows how the flow came about (which draft, which
problems, which correction).

| Step | What happens |
|---|---|
| `blocks` | `flow_building_blocks`: the project's agents, tasks, flows, and the tools with their arguments and data fields; with *Flow to change*, the files of the agents and tasks it uses, so the builder can change them too |
| `draft` | `vaf_flow_writer` writes the flow (and a new task or agent, if it needs one) |
| `check_1` | `check_flow_draft`: the editor's check, plus YAML errors and the task file; with *Example inputs* and no errors also a trial run on them (the result names what ran) |
| `round_2` | With errors: a correction with only these problems (and, with *Flow to change*, that flow, so a cut-off draft gets its missing parts from it), then the check again |
| `round_3` | Still errors: a second correction and a last check |
| `review` | Only with *Design review*: `vaf_flow_reviewer` answers the questions of `DESIGN_CHECKLIST` from the request, the outline, the files and what the flow's tools give (task `vaf_review_flow`) |
| `result` | The flow, task and agent as code blocks, what the last check found, and the design checklist: the steps as facts (what runs on a model, with how many tools; what a loop goes over; where a person reviews) and the questions in `DESIGN_CHECKLIST`, with the review's answers beside them |

Nothing is saved: **→ Flow editor**, **→ Task inspector** and **→ Agent
inspector** under the result take the files into their editors, where you
check and save them (agent and task first, then the flow).
More rounds are one more `then` block; fewer, delete `round_3`.

```python
# Code fences built from parts: three backticks in a line would end this block
FENCE, OUTER = "`" * 3, "`" * 4

# The check finds what is wrong; whether the design is good, you decide.
# Change or add questions here: they are shown under every result. What the
# check already reports (a review before approve: true, unknown tools) is
# not asked here: fewer questions, a faster and more careful review.
DESIGN_CHECKLIST = [
    "A model only where judgment is needed: filtering, comparing dates or numbers, grouping and "
    "counting belong in a script step, reading files in a tool step.",
    "Each agent fits its step: no tools for text work, only the tools it needs otherwise.",
    "Thinking and the largest model only in the step that judges (reads a whole text, decides who, "
    "what, which); small models without thinking for the steps that rephrase or fill in.",
    "Text the flow writes in a fixed form (a list for a review) is written and read back by scripts, "
    "not by agents.",
    "The loops go over what the request means: 'per customer' is not 'per invoice'.",
    "Each agent step gets one piece (an item, a group, a short summary), not all the data: "
    "prepare in a script, one agent call per item in a loop, join in a script; its card shows "
    "how full the context got.",
    "Each loop's on_error fits: collect for data from outside (web pages, mails, files) or a model "
    "call per item, and always when a later step pairs its results with another list by position; "
    "continue only when each result stands alone and a missing one is fine; none (the run stops) "
    "only when a missing item would make the result wrong, and then the description says so. "
    "The steps after a collect loop handle its error entries.",
    "The values fit: folders, ids, which folder or file a tool reads from or writes to; a review "
    "before a change shows what will happen.",
    "The flow's description says what it really does.",
    "The prompts of its tasks and agents work for other inputs than the example: they do not name "
    "the example's content (its topic, its parts, its names).",
]


MARKS = {"ok": "✓", "concern": "⚠", "unsure": "?"}


def _files(check):
    return [check["flow"]] + check["task_files"] + check.get("agent_files", [])


def review_input(check):
    """What the reviewer judges: the same facts and questions the result shows."""
    return {
        "outline": "\n".join(check.get("outline") or []),
        "files": "\n\n".join(f"{FENCE}markdown\n{block.strip()}\n{FENCE}" for block in _files(check)),
        # What each tool gives in a flow: the reviewer would guess it otherwise
        "tools": "\n".join(check.get("tool_notes") or []) or "-",
        "questions": "\n".join(f"{n}. {q}" for n, q in enumerate(DESIGN_CHECKLIST, 1)),
    }


def _answers(review):
    """The reviewer's answers by question number; a broken answer counts as none."""
    found = {}
    for answer in (review or {}).get("answers", []) if isinstance(review, dict) else []:
        if isinstance(answer, dict) and isinstance(answer.get("question"), int):
            found[answer["question"]] = answer
    return found


def result(check, review=None):
    report = f"{FENCE}text\n{check['report']}\n{FENCE}"
    if check["errors"]:
        found = f"After two corrections the check still finds {check['errors']} error(s); fix them in the editor:\n\n{report}"
    elif check["warnings"]:
        found = f"The check finds no errors, {check['warnings']} hint(s):\n\n{report}"
    else:
        found = "The check finds no problems."
    if check.get("trial"):
        found += f"\n\n{check['trial']}"
    # Concerns of the design review up here: below the checklist they were easy to miss
    concerns = [(n, a) for n, a in sorted(_answers(review).items()) if a.get("verdict") == "concern"]
    if concerns:
        found += f"\n\n**Design review: {len(concerns)} concern(s)** (see the checklist below):\n\n" + "\n".join(
            f"- ⚠ {str(a.get('reason', '')).strip()}" for _, a in concerns)
    elif _answers(review):
        found += "\n\nDesign review: no concerns."
    files = "\n\n".join(f"{OUTER}markdown\n{block.strip()}\n{OUTER}" for block in _files(check))
    review_text = "**Before you save: the design**\n\n"
    if check.get("outline"):
        review_text += "What the flow does, step by step:\n\n" + "\n".join(check["outline"]) + "\n\n"
    answers = _answers(review)
    if not answers:
        review_text += "Check it against these questions:\n\n" + "\n".join(f"- {q}" for q in DESIGN_CHECKLIST)
        return f"{files}\n\n{found}\n\n{review_text}"
    review_text += ("Check it against these questions; beside them the design review of vaf_flow_reviewer "
                    "(✓ ok, ⚠ concern, ? unsure), a second opinion, not a verdict:\n\n")
    for number, question in enumerate(DESIGN_CHECKLIST, 1):
        answer = answers.get(number)
        review_text += f"- {question}\n"
        if answer:
            mark = MARKS.get(str(answer.get("verdict")), "?")
            review_text += f"  {mark} *{answer.get('reason', '').strip()}*\n"
    return f"{files}\n\n{found}\n\n{review_text}"
```
