---
id: py2prompt_code_audit
name: Static Audit & LLM Synthesis
steps:
  # Step 1: Execute Python script
  - id: step_py2prompt
    type: script
    script_id: py2prompt
    input_mapping:
      target_file: initial_inputs.target_file

  # Step 2: LLM Agent consumes both raw code & ruff output
  - id: step_synthesis_review
    type: agent
    agent_id: code_review_agent
    task_id: review_code
    input_mapping:
      target_file: initial_inputs.target_file
      audit_report: steps.step_py2prompt
---