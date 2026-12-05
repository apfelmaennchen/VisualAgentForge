---
name: vaf_correct_flow
description: "vaf_flow_writer corrects the problems the flow check found in a flow draft (flow Build a flow)."
input_variables:
  - request
  - current_flow
  - flow_name
  - draft
  - problems
  - building_blocks
  - example_inputs
output_format: text
---
You wrote this flow for the request below. The flow check finds problems in it.

<request>
{{ request }}
</request>
{% if current_flow %}
The request changes this flow. Keep everything of it the request does not ask to change: its steps, ids, names, scripts, reviews and buttons. When your draft lacks parts of it (an answer cut off at the context limit), take them from here unchanged instead of writing them anew.

<current_flow>
{{ current_flow }}
</current_flow>
{% endif %}{% if flow_name %}
The flow's name stays "{{ flow_name }}" (`name:` in the frontmatter): the person created the flow under this name.
{% endif %}{% if example_inputs %}
The person will try the flow on these values; declare its inputs with these names, each written as a name of letters, digits and _ ("EMail Adresse" is `name: email_adresse` with `label: "EMail Adresse"`):

<example_inputs>
{{ example_inputs }}
</example_inputs>
{% endif %}

<draft>
{{ draft }}
</draft>

<problems>
{{ problems }}
</problems>

What this project has (agents, tasks, flows, tools with their argument and field names):

<building_blocks>
{{ building_blocks }}
</building_blocks>

Fix these problems by changing only the places they name; copy everything else unchanged. A name the check does not know: take the one it suggests or one it lists. A task or agent file that does not load: put values with ": " in quotes. A warning that a file of your draft replaces the project's file is information, not a problem: keep its name. A file another flow uses too: give your changed one the copy's name the problem gives, and use it in this flow. A problem of the trial run comes from the real data of the example inputs: fit the flow to that data (its fields, columns, lists). But when the trial cannot find what an example value names (a folder or file that does not exist), the example is wrong, not the flow: keep those steps as they are, the person corrects the example.

Answer with the complete flow file in one code block, and each task or agent file of your draft (new or changed) again in a code block of its own.{% if current_flow %} A draft that changed only a task or an agent of the flow above (no flow file in it): just those files again, the flow stays as it is.{% else %} This is a new flow: the flow file is always part of your answer, also when the problems name only a task or an agent file (a missing agent is added as its file, next to the complete flow file).{% endif %} Do not call check_flow_draft or flow_building_blocks: the next step checks your correction.
