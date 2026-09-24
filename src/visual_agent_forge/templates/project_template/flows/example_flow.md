---
id: example_flow
name: Visual Agent Forge - example workflow
description: This workflow demonstrates input and variable handling as well as inline Python scripts.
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

  # A command works as well (execution_mode: cli, e.g. script: "pandoc --version");
  # the date comes from Python here, as `date` is no program on Windows
  - id: current_date
    type: script
    script: today
    execution_mode: python

  - id: stats
    type: script
    script: research_stats
    execution_mode: python
    inputs:
      text: "{{ steps.websearch }}"

  - id: summarize
    type: agent
    agent_id: default_agent
    task_id: summarize_task
    inputs:
      date: "{{ steps.current_date }}"
      research_data: "{{ steps.websearch }}"
---

### Visual Agent Forge - example workflow
This workflow demonstrates input and variable handling as well as inline Python scripts.

### Inline Python Scripts

```python
import datetime


def today():
    return datetime.date.today().isoformat()


def research_stats(text):
    """Size of the research, e.g. to decide whether it needs a summary at all."""
    words = str(text).split()
    return {"words": len(words), "sources": str(text).count("http")}
```