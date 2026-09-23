---
id: parallel_research_flow
name: Parallel Topic Research
steps:
  - id: generate_topics
    type: script
    script: get_topics
    execution_mode: python
    inputs:

  - id: research_loop
    type: loop
    over: "{{ steps.generate_topics }}"
    item_var: topic
    concurrency: 1          # max. number of parallel execution [depends on OLLAMA_NUM_PARALLEL]
    output_mode: all        # returns a list of all results [all or last_only]
    steps:
      - id: websearch
        type: agent
        agent_id: default_agent
        task_id: websearch_task
        inputs:
          topic: "{{ topic }}"
          index: "{{ loop.index }}"
  - id: summarize
    type: agent
    agent_id: default_agent
    task_id: summarize_task
    inputs:
      date: "N/A"
      hello: "N/A"
      research_data: "{{ steps.research_loop }}"
---

### Visual Agent Forge - example workflow
This workflow demonstrates input and variable handling as well as CLI and Python inline scripts.

### Inline Python Scripts

```python #get_topics
def get_topics():
    return ["beiersdorf", "tesa", "Volkswagen"]
```