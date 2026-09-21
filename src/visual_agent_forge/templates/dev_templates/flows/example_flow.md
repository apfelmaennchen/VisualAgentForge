---
id: example_pipeline
name: Multi-Source Data Pipeline
description: Demonstrates inline Python execution, disk-based Python script execution, CLI process invocation, and LLM summary generation.
steps:

  - id: run_linter
    type: script
    script: ruff
    execution_mode: cli
    inputs:
      args: "check --select E,F,B,S,UP,I --output-format json --no-fix --exit-zero {{ inputs.target_file }}"

  - id: fetch_code
    type: script
    script: cat
    execution_mode: cli
    inputs:
      args: "{{ target_file }}"

  - id: clean_ruff_output
    type: script
    script: clean_ruff_output
    execution_mode: python
    inputs:
      report: "{{ steps.run_linter.output }}"
      
  - id: code_review
    type: agent
    name: "Run Code Review Agent"
    agent_id: code_review_agent
    task_id: review_code
    inputs:
      target_file: "{{ inputs.target_file }}"
      code: "{{ steps.fetch_code.output }}"
      audit_report: "{{ steps.clean_ruff_output.output }}"
---

### Scripts

```python #clean_ruff_output
import json
import codecs
from typing import Any, Dict, List, Union

def clean_ruff_output(report: Union[str, List, Dict], **kwargs) -> List[Dict[str, Any]]:
    """Clean and structure Ruff linter JSON output reliably."""
    if not report:
        return []

    # 1. Handle native Python list or dict directly
    if isinstance(report, (list, dict)):
        ruff_data = report
    else:
        raw_str = str(report).strip()
        
        # 2. Decode literal backslash-escaped strings if present (e.g., "\\n", "\\\"")
        if raw_str.startswith('"') and raw_str.endswith('"'):
            try:
                raw_str = json.loads(raw_str)
            except Exception:
                pass

        # Unescape unicode/string escape artifacts if double-encoded
        if "\\n" in raw_str or '\\"' in raw_str:
            try:
                raw_str = codecs.decode(raw_str, "unicode_escape")
            except Exception:
                pass

        # 3. Handle string truncation gracefully by locating the last complete JSON object
        try:
            ruff_data = json.loads(raw_str)
        except json.JSONDecodeError:
            # Attempt to salvage truncated JSON array
            last_bracket = raw_str.rfind("}")
            if last_bracket != -1:
                salvaged = raw_str[: last_bracket + 1]
                if not salvaged.endswith("]"):
                    salvaged += "]"
                try:
                    ruff_data = json.loads(salvaged)
                except Exception:
                    return [{"message": "Linter output truncated; unable to parse JSON.", "raw": raw_str[:300]}]
            else:
                return [{"message": "Invalid JSON format in linter report.", "raw": raw_str[:300]}]

    if not isinstance(ruff_data, list):
        return []

    # 4. Extract only essential fields
    clean_items = []
    for item in ruff_data:
        if isinstance(item, dict):
            clean_items.append({
                "line": item.get("location", {}).get("row"),
                "column": item.get("location", {}).get("column"),
                "code": item.get("code"),
                "message": item.get("message"),
                "filename": item.get("filename"),
            })

    return clean_items
```

### Documentation
