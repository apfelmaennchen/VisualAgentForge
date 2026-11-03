---
name: vaf_review_flow
description: "vaf_flow_reviewer answers the design checklist for a flow draft (flow Build a flow, option Design review)."
input_variables:
  - request
  - outline
  - files
  - tools
  - questions
output_format: json
output_schema:
  type: object
  properties:
    answers:
      type: array
      items:
        type: object
        properties:
          question:
            type: integer
            description: The question's number
          verdict:
            type: string
            enum: [ok, concern, unsure]
          reason:
            type: string
            description: One or two sentences, naming the step
        required: [question, verdict, reason]
  required: [answers]
---
Someone asked for a flow:

<request>
{{ request }}
</request>

The flow that was written for it, step by step:

<outline>
{{ outline }}
</outline>

Its files (the flow, and the tasks and agents it brings along):

<files>
{{ files }}
</files>

What the flow's tools give in a flow (a tool step's result has exactly this shape: text, or these fields):

<tools>
{{ tools }}
</tools>

Answer each of these questions about the design, by its number:

<questions>
{{ questions }}
</questions>

For each question: ok, concern (the person should change something before saving) or unsure (you cannot tell from what you see; say what to check), with one or two sentences why, naming the step.
