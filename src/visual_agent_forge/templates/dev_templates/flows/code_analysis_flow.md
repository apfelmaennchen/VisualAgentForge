---
id: self_contained_code_audit
name: Self-Contained Static Audit & LLM Synthesis
steps:
  # Step 1: Execute inline Python script
  - id: step_ruff_check
    type: script
    script_id: run_ruff_check
    input_mapping:
      target_file: initial_inputs.target_file

  # Step 2: LLM Agent consumes both raw code & ruff output
  - id: step_synthesis_review
    type: agent
    agent_id: code_review_agent
    task_id: review_code
    input_mapping:
      target_file: initial_inputs.target_file
      audit_report: steps.step_ruff_check
---

# Self-Contained Flow Execution

This flow extracts structural code properties using local Python scripts defined directly in this document, then feeds the aggregated results to an LLM agent.

## Scripts
```python #run_ruff_check
import json
import os
import shutil
import subprocess
from pathlib import Path

target_file_str = os.getenv("TARGET_FILE", "")

report = []

# 1. Expand ~ and resolve absolute path
target_path = Path(target_file_str).expanduser().resolve() if target_file_str else None

source_code = ""
if target_path and target_path.exists():
    try:
        source_code = target_path.read_text(encoding="utf-8")
    except Exception as e:
        source_code = f"<!-- Error reading file: {e} -->"
else:
    source_code = f"<!-- File not found: {target_file_str} (Resolved: {target_path}) -->"

report.append(f'<source_file path="{target_file_str}">\n{source_code}\n</source_file>')

# 2. Prepare PATH environment
env = os.environ.copy()
user_bin = str(Path.home() / ".local" / "bin")
if user_bin not in env.get("PATH", ""):
    env["PATH"] = f"{user_bin}:{env.get('PATH', '')}"

ruff_bin = shutil.which("ruff", path=env["PATH"]) or "ruff"

# 3. Execute Ruff with debug fallbacks
if target_path and target_path.exists():
    try:
        # Run Ruff with all default rules enabled to ensure output
        res = subprocess.run(
            [ruff_bin, "check", "--output-format", "json", str(target_path)],
            capture_output=True,
            text=True,
            env=env
        )
        
        stdout_data = res.stdout.strip()
        stderr_data = res.stderr.strip()

        if stdout_data:
            try:
                ruff_data = json.loads(stdout_data)
                clean_ruff = [
                    {
                        "line": item.get("location", {}).get("row"),
                        "col": item.get("location", {}).get("column"),
                        "code": item.get("code"),
                        "message": item.get("message"),
                        "fix": item.get("fix", {}).get("message") if item.get("fix") else None
                    }
                    for item in ruff_data
                ]
                report.append(f'<tool name="ruff" count="{len(clean_ruff)}">\n{json.dumps(clean_ruff, indent=2)}\n</tool>')
            except json.JSONDecodeError:
                report.append(f'<tool name="ruff" error="json_parse_error">\n{stdout_data}\n</tool>')
        elif stderr_data:
            report.append(f'<tool name="ruff" error="cli_stderr">\n{stderr_data}\n</tool>')
        else:
            # 0 violations found
            report.append('<tool name="ruff" status="clean">\n[]\n</tool>')

    except FileNotFoundError:
        report.append('<!-- Executable "ruff" not found in PATH or ~/.local/bin -->')
    except Exception as e:
        report.append(f'<!-- Exception running ruff: {e} -->')
else:
    report.append('<!-- Skipped ruff check: target file does not exist -->')

print("\n".join(report))
```

