---
name: Answer an email
description: The email agent drafts a reply, you check and edit it, then the flow sends it and marks the mail as answered.
session_history: false
inputs:
  - name: email
    type: text
    label: Which email
    description: 'A search, e.g. FROM "anna@example.com" or SUBJECT "offer" (the newest match), or an email ID'
  - name: intent
    type: textarea
    label: What should the reply say?
    default: Thank them and confirm.
output: result
steps:
  # 1. An agent with the mail tools loads the skill email_replies and
  #    returns the draft as data (task with an output schema); nothing is sent
  - id: draft
    type: agent
    agent_id: email_manager
    task_id: draft_reply
    inputs:
      email: "{{ inputs.email }}"
      intent: "{{ inputs.intent }}"

  # 2. You read the draft and change it where you like; the run waits here
  - id: review
    type: hitl
    message: "**{{ steps.draft.sender }}** wrote: {{ steps.draft.summary }} Check the reply before it is sent."
    form:
      - name: decision
        type: choice
        options: [send, discard]
      - name: to
        type: list
        label: To
        default: "{{ steps.draft.to }}"
      - name: subject
        type: text
        label: Subject
        default: "{{ steps.draft.subject }}"
      - name: body
        type: textarea
        label: Text
        default: "{{ steps.draft.body }}"

  # 3. Only after "send": two tool steps, no model. Sending needs a person's
  #    approval; 'approve: true' says the review above was that approval
  - id: route
    type: condition
    condition: "steps.review.decision == 'send'"
    then:
      - id: send
        type: tool
        tool: smtp_send_email
        approve: true
        inputs:
          to_addresses: "{{ steps.review.to }}"
          subject: "{{ steps.review.subject }}"
          body: "{{ steps.review.body }}"
      - id: mark_answered
        type: tool
        tool: imap_set_flags
        inputs:
          email_ids: ["{{ steps.draft.email_id }}"]
          flag: \Answered

  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      review: "{{ steps.review }}"
---

### Answer an email

A reply with a person in the loop, and no model deciding whether to send:

| Step | Shows |
|---|---|
| `draft` | a slim agent (`email_manager`) that loads one skill for the job, a task with an output schema |
| `review` | a form pre-filled from the draft: you edit recipients, subject and text, or discard it |
| `route` | a condition on your decision |
| `send`, `mark_answered` | **tool steps**: `smtp_send_email` with `approve: true` (your review is the approval), then the mail is flagged `\Answered` |
| `result` | inline Python: one line on what happened |

Needs the IMAP and SMTP settings of the project's `.env`.

```python
def result(review):
    if review.get("decision") != "send":
        return "Not sent: the draft was discarded."
    return f"Sent '{review['subject']}' to {', '.join(review['to'])}; the email is marked as answered."
```
