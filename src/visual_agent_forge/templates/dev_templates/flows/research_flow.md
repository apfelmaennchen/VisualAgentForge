---
id: research_flow
name: Web Research & Executive Summary Flow
description: Kombiniert Agents und Tasks zu einer Pipeline.
steps:
  - id: step_search
    type: agent
    agent_id: default_agent
    task_id: web_search_task
    inputs:
      topic: "{{ initial_inputs.topic }}"

  - id: step_summarize
    type: agent
    agent_id: default_agent
    task_id: summarize_task
    inputs:
      research_data: "{{ steps.step_search }}"
---

# Web Research Pipeline
Verbindet den Search Agent mit dem Web Search Task und im nächsten Schritt den Writer Agent mit dem Summarize Task.