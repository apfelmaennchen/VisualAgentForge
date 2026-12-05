---
name: vaf_draft_flow
description: "vaf_flow_writer writes a flow file from a description, or changes an existing flow (flow Build a flow)."
input_variables:
  - request
  - current_flow
  - flow_name
  - building_blocks
  - example_inputs
output_format: text
---
{% if current_flow %}Change this flow of Visual Agent Forge as described below. Keep everything the description does not ask to change.

<current_flow>
{{ current_flow }}
</current_flow>
{% else %}Write a flow for Visual Agent Forge that does what is described below.{% if flow_name %} Its name is "{{ flow_name }}" (`name:` in the frontmatter): the person created the flow under this name.{% endif %}
{% endif %}
<request>
{{ request }}
</request>
{% if example_inputs %}
The person will try the flow on these values; declare its inputs with these names, each written as a name of letters, digits and _ ("EMail Adresse" is `name: email_adresse` with `label: "EMail Adresse"`):

<example_inputs>
{{ example_inputs }}
</example_inputs>
{% endif %}

What this project has; use only these agents, tasks, flows and tools, with exactly these argument and field names (a new task or agent you write yourself):

<building_blocks>
{{ building_blocks }}
</building_blocks>

Follow your skill flow_authoring. Answer with the complete flow file in one code block; if the flow needs a new task, the task file in a code block of its own; if no agent of the project fits a step (text work runs best on an agent without tools), a new agent file in a code block of its own. To change an agent or task the flow uses (its model options, its prompt, its fields), answer with its complete file: under the same name if only this flow uses it (it replaces the project's file), under the copy's name the building blocks give if another flow uses it too (rate_source_v2; use that name in this flow). A new one gets a name of its own.{% if current_flow %} When the request changes only an agent or a task of the flow above, answer with just that file: the flow stays as it is.{% else %} This is a new flow: the complete flow file is always part of your answer.{% endif %} Do not call check_flow_draft or flow_building_blocks: you have the building blocks above, and the next step checks your draft.
