---
name: draft_task_mail
description: "A short mail to one person with their tasks from a meeting."
input_variables:
  - who
  - tasks
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
    body:
      type: string
  required: [subject, body]
---
Write a short mail to **{{ who }}** with the tasks the meeting gave them:

{{ tasks }}

- A greeting with the name, the tasks as a list with their dates, a short closing line.
- In the language of the tasks.
