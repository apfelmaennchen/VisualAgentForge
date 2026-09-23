---
name: Research with review
description: An agent drafts, a person reviews, the answer decides how the flow continues.
session_history: false
inputs:
  - name: topic
    type: text
    label: Topic
    description: What to research; you review the draft before it is summarised
steps:
  - id: draft
    type: agent
    agent_id: default_agent
    task_id: websearch_task
    inputs:
      topic: "{{ inputs.topic }}"

  # The run stops here until someone answers in the run view.
  # The answer is the step result: {{ steps.review.decision }}, {{ steps.review.notes }}
  - id: review
    type: hitl
    message: "Please review the research on **{{ inputs.topic }}**."
    show: "{{ steps.draft }}"
    form:
      - name: decision
        type: choice
        options: [approve, rework]
      - name: notes
        type: textarea
        label: What should be improved?
        required: false

  - id: route
    type: condition
    condition: "steps.review.decision == 'approve'"
    then:
      - id: summarize
        type: agent
        agent_id: default_agent
        task_id: summarize_task
        inputs:
          date: "N/A"
          hello: "N/A"
          research_data: "{{ steps.draft }}"
    else:
      - id: rework
        type: agent
        agent_id: default_agent
        task_id: websearch_task
        inputs:
          topic: "{{ inputs.topic }} (reviewer notes: {{ steps.review.notes }})"
---

### Research with review

Shows the two control steps:

- **hitl**: the run waits for a person. The run view shows the message, the
  draft and a small form; the answers become the step result.
- **condition**: runs the `then` steps if the expression is true, otherwise
  the `else` steps. Here the reviewer's decision picks the branch.
