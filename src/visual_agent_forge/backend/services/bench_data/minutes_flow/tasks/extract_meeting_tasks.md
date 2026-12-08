---
name: extract_meeting_tasks
description: "Every task a meeting transcript agrees on, once: who, what, until when."
input_variables:
  - transcript
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          who:
            type: string
            description: "The first name of the person who does it; 'alle' for everyone; empty when nobody took it on"
          what:
            type: string
            description: "The task in a short sentence"
          until:
            type: string
            description: "The deadline as said in the meeting ('bis Freitag', '27. November'); empty when none was said"
        required: [who, what, until]
  required: [tasks]
---
The transcript of a meeting:

{{ transcript }}

List every task the meeting agreed on: who does what, until when.

- Each task once. A task said several times, in other words or in a closing summary, is one task: merge them.
- What is said later wins: a corrected date, a task handed to someone else. The person is the one who does it in the end.
- A task nobody takes on gets an empty `who`; a task for everyone gets `alle`.
- Chairing, asking or summing up does not make someone responsible: the person is the one who says they will do it, or is given it and agrees.
- No tasks: what is done already, ideas, questions, decisions to talk about it later, things that need nobody to act.
- Write in the transcript's language.
