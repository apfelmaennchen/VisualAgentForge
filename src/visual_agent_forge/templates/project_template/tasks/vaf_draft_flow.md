---
name: vaf_draft_flow
description: "vaf_builder writes a flow file from a description, or changes an existing flow (flow Build a flow)."
input_variables:
  - request
  - current_flow
output_format: text
---
{% if current_flow %}Change this flow of Visual Agent Forge as described below. Keep everything the description does not ask to change.

<current_flow>
{{ current_flow }}
</current_flow>
{% else %}Write a flow for Visual Agent Forge that does what is described below.
{% endif %}
<request>
{{ request }}
</request>

Follow your skill flow_authoring. Answer with the complete flow file in one code block and, if the flow needs a new task, the task file in a second code block. Do not call check_flow_draft: the next step checks your draft.
