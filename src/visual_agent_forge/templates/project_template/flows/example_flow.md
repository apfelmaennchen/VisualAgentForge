---
id: example_flow
name: Visual Agent Forge - example workflow
description: This workflow demonstrates input and variable handling as well as CLI and Python inline scripts.
inputs:
  - name: topic
    type: text
    label: Topic
    description: What to research, e.g. 'heat pumps in older buildings'
steps:
  - id: websearch
    type: agent
    agent_id: default_agent
    task_id: websearch_task
    inputs:
      topic: "{{ inputs.topic }}"

  - id: current_date
    type: script
    script: date
    execution_mode: cli
    inputs:
      args: ""

  - id: hello_world
    type: script
    script: hello
    execution_mode: python
    inputs:

  - id: summarize
    type: agent
    agent_id: default_agent
    task_id: summarize_task
    inputs:
      date: "{{ steps.current_date }}"
      hello: "{{ steps.hello_world }}"
      research_data: "{{ steps.websearch }}"
---

### Visual Agent Forge - example workflow
This workflow demonstrates input and variable handling as well as CLI and Python inline scripts.

### Inline Python Scripts

```python #hello
import datetime

def hello():
    return "VAF says hello to all agents out there!"
```